"""Excel import: read → validate (structure, rows, cross references) → diff → commit.

Nothing touches the database before ``commit``, which runs inside the caller's transaction.
"""

import csv
import io
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import PurePath
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.domain.time_grid import DAY_ABBR_FR, parse_time
from app.importers.common import Issue, norm_code, slug, strip_accents, suggest
from app.importers.template_spec import HEADER_ALIASES, SHEETS

CAPACITY_DEFAULTS = {"AMPHI": 200, "SALLE_TD": 40, "SALLE_INFO": 30, "SALLE_TP": 24, "SALLE_TP_PHYSIQUE": 24,
                     "SALLE_TP_CHIMIE": 24, "LABO": 24, "ATELIER": 20, "BIBLIOTHEQUE": 30}
DEFAULT_HEADCOUNT = 60
ROOM_TYPE_NAMES = {"AMPHI": "Amphithéâtre", "SALLE_TD": "Salle de TD", "SALLE_INFO": "Salle informatique",
                   "SALLE_TP": "Salle de TP", "SALLE_TP_PHYSIQUE": "Salle de TP physique",
                   "SALLE_TP_CHIMIE": "Salle de TP chimie", "LABO": "Laboratoire", "ATELIER": "Atelier",
                   "BIBLIOTHEQUE": "Bibliothèque"}
KINDS = ("CM", "TD", "TP", "CM_TD", "CM_TP", "TD_TP", "CM_TD_TP")
PREFERENCE_KINDS = {"JOUR_PREFERE": "PREFERRED_DAY", "JOUR_A_EVITER": "AVOID_DAY",
                    "CRENEAU_PREFERE": "PREFERRED_SLOT", "CRENEAU_A_EVITER": "AVOID_SLOT"}

Row = tuple[int, dict[str, Any]]


# --------------------------------------------------------------------------- reading
def read_file(content: bytes, filename: str) -> tuple[dict[str, list[Row]], list[Issue]]:
    """Read a workbook (or a single-sheet CSV named after its sheet) into raw rows."""
    issues: list[Issue] = []
    suffix = PurePath(filename).suffix.lower()
    tables: dict[str, list[tuple[Any, ...]]] = {}
    if suffix == ".csv":
        sheet = next((s for s in SHEETS if s.lower() == PurePath(filename).stem.lower()), None)
        if not sheet:
            return {}, [Issue(filename, None, None, "ERROR",
                              "Un fichier CSV doit porter le nom d'une feuille (ex. Salles.csv).")]
        text = content.decode("utf-8-sig", errors="replace")
        tables[sheet] = [tuple(r) for r in csv.reader(io.StringIO(text))]
    else:
        try:
            wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        except Exception as exc:  # corrupted or not a workbook
            return {}, [Issue("—", None, None, "ERROR", f"Fichier illisible : {exc}")]
        for ws in wb.worksheets:
            if ws.title in SHEETS:
                tables[ws.title] = [tuple(r) for r in ws.iter_rows(values_only=True)]
        if not tables:
            return {}, [Issue("—", None, None, "ERROR", "Aucune feuille reconnue dans ce classeur.")]
        for name in ("Parametres", "Grilles", "Promotions"):
            if name not in tables:
                issues.append(Issue(name, None, None, "WARNING", f"Feuille « {name} » absente."))

    result: dict[str, list[Row]] = {}
    for sheet, rows in tables.items():
        if not rows:
            continue
        headers = [slug(str(h or "").rstrip("* ")).lower() for h in rows[0]]
        headers = [HEADER_ALIASES.get(h, h) for h in headers]
        expected = [h.rstrip("*") for h, _ in SHEETS[sheet]]
        missing = [h.rstrip("*") for h, _ in SHEETS[sheet] if h.endswith("*") and h.rstrip("*") not in headers]
        if missing:
            issues.append(Issue(sheet, 1, ", ".join(missing), "ERROR",
                                f"Colonne(s) obligatoire(s) absente(s) : {', '.join(missing)}."))
            continue
        start = 2
        descriptions = [d for _, d in SHEETS[sheet]]
        if len(rows) > 1 and str(rows[1][0] or "") == descriptions[0]:
            start = 3
        data: list[Row] = []
        for number, row in enumerate(rows[start - 1:], start):
            values = {h: (v.strip() if isinstance(v, str) else v)
                      for h, v in zip(headers, row, strict=False) if h in expected}
            if any(v not in (None, "") for v in values.values()):
                data.append((number, values))
        result[sheet] = data
    return result, issues


# --------------------------------------------------------------------------- validation
Fields = dict[str, Any]


@dataclass
class Dataset:
    """Typed records keyed by natural codes."""

    params: dict[str, str] = field(default_factory=dict)
    grids: dict[str, list[Fields]] = field(default_factory=dict)
    departments: dict[str, Fields] = field(default_factory=dict)
    programs: dict[str, Fields] = field(default_factory=dict)
    promotions: dict[str, Fields] = field(default_factory=dict)
    groups: dict[tuple[str, str], Fields] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)
    teachers: dict[str, Fields] = field(default_factory=dict)
    unavailabilities: list[Fields] = field(default_factory=list)
    preferences: list[Fields] = field(default_factory=list)
    rooms: dict[str, Fields] = field(default_factory=dict)
    availabilities: list[Fields] = field(default_factory=list)
    reservations: list[Fields] = field(default_factory=list)
    modules: dict[tuple[str, str], Fields] = field(default_factory=dict)
    requirements: list[Fields] = field(default_factory=list)
    locks: list[Fields] = field(default_factory=list)
    sheets: set[str] = field(default_factory=set)


class _Reader:
    """Typed access to one row, collecting issues instead of raising."""

    def __init__(self, sheet: str, number: int, values: dict[str, Any], issues: list[Issue]) -> None:
        self.sheet, self.number, self.values, self.issues = sheet, number, values, issues
        self.ok = True

    def error(self, column: str, message: str, value: object = None, suggestion: str | None = None) -> None:
        self.ok = False
        self.issues.append(Issue(self.sheet, self.number, column, "ERROR", message,
                                 None if value is None else str(value), suggestion))

    def warn(self, column: str, message: str, value: object = None, suggestion: str | None = None) -> None:
        self.issues.append(Issue(self.sheet, self.number, column, "WARNING", message,
                                 None if value is None else str(value), suggestion))

    def text(self, column: str, required: bool = False) -> str:
        value = self.values.get(column)
        text = "" if value is None else str(value).strip()
        if required and not text:
            self.error(column, f"La colonne « {column} » est obligatoire.")
        return text

    def code(self, column: str, required: bool = False) -> str:
        text = self.text(column, required)
        return norm_code(text) if text else ""

    def codes(self, column: str) -> list[str]:
        return [norm_code(p) for p in re.split(r"[;,]", self.text(column)) if p.strip()]

    def integer(self, column: str, required: bool = False, lo: int = 0, hi: int = 100_000) -> int | None:
        text = self.text(column, required)
        if not text:
            return None
        try:
            number = int(float(text.replace(",", ".")))
        except ValueError:
            self.error(column, f"Un nombre entier est attendu dans « {column} ».", text)
            return None
        if not lo <= number <= hi:
            self.error(column, f"« {column} » doit être compris entre {lo} et {hi}.", text)
            return None
        return number

    def boolean(self, column: str, default: bool = False) -> bool:
        text = self.text(column).upper()
        if not text:
            return default
        if text in ("OUI", "O", "1", "TRUE", "VRAI", "YES"):
            return True
        if text in ("NON", "N", "0", "FALSE", "FAUX", "NO"):
            return False
        self.error(column, f"OUI ou NON attendu dans « {column} ».", text)
        return default

    def day(self, column: str, required: bool = True) -> str | None:
        text = strip_accents(self.text(column, required)).upper()[:3]
        if not text:
            return None
        if text not in DAY_ABBR_FR:
            self.error(column, "Jour inconnu (LUN..SAM attendu).", self.values.get(column), suggest(text, DAY_ABBR_FR))
            return None
        return DAY_ABBR_FR[text]

    def time(self, column: str) -> int | None:
        raw = self.values.get(column)
        if raw in (None, ""):
            self.error(column, f"La colonne « {column} » est obligatoire.")
            return None
        try:
            return parse_time(raw)
        except ValueError:
            self.error(column, "Heure illisible (HH:MM attendu).", raw)
            return None

    def interval(self) -> tuple[int, int] | None:
        start, end = self.time("debut"), self.time("fin")
        if start is None or end is None:
            return None
        if start >= end:
            self.error("fin", "L'heure de fin doit suivre l'heure de début.", self.values.get("fin"))
            return None
        return start, end

    def ref(self, column: str, code: str, known: object, label: str) -> bool:
        if code and code not in known:  # type: ignore[operator]
            self.error(column, f"{label} « {code} » introuvable.", code, suggest(code, known))
            return False
        return bool(code)



@dataclass(frozen=True)
class Known:
    """Codes already in the database, so that partial files can reference them."""

    grids: frozenset[str] = frozenset()
    departments: frozenset[str] = frozenset()
    programs: frozenset[str] = frozenset()
    promotions: dict[str, str] = field(default_factory=dict)  # code -> grid code
    groups: frozenset[tuple[str, str]] = frozenset()
    teachers: frozenset[str] = frozenset()
    rooms: frozenset[str] = frozenset()
    modules: frozenset[tuple[str, str]] = frozenset()


def known_codes(db: Session, term_id: str | None) -> Known:
    grids = {g.id: g.code for g in db.scalars(select(m.TimeGrid))}
    promos = list(db.scalars(select(m.Promotion).where(m.Promotion.term_id == term_id)))
    promo_code = {p.id: p.code for p in promos}
    return Known(
        frozenset(grids.values()),
        frozenset(db.scalars(select(m.Department.code))),
        frozenset(db.scalars(select(m.Program.code))),
        {p.code: grids[p.time_grid_id] for p in promos},
        frozenset((promo_code[g.promotion_id], g.code) for g in db.scalars(select(m.StudentGroup))
                  if g.promotion_id in promo_code),
        frozenset(db.scalars(select(m.Teacher.code))),
        frozenset(db.scalars(select(m.Room.code))),
        frozenset((promo_code[x.promotion_id], x.code) for x in db.scalars(select(m.Module))
                  if x.promotion_id in promo_code),
    )


def validate(tables: dict[str, list[Row]], known: Known) -> tuple[Dataset, list[Issue]]:
    data = Dataset(sheets=set(tables))
    issues: list[Issue] = []

    def rows(sheet: str) -> Iterator[_Reader]:
        for number, values in tables.get(sheet, []):
            yield _Reader(sheet, number, values, issues)

    def unique(r: _Reader, store: dict[Any, Fields], key: Any, record: Fields, column: str = "code") -> None:
        if key in store:
            r.error(column, "Code en double dans la feuille.", key if isinstance(key, str) else "/".join(key))
        elif r.ok:
            store[key] = record

    for r in rows("Parametres"):
        key, value = r.text("cle", True), r.values.get("valeur")
        if isinstance(value, datetime):
            value = value.date()
        data.params[key] = str(value or "").strip()
    for key in ("date_debut", "date_fin"):
        if data.params.get(key):
            try:
                date.fromisoformat(data.params[key])
            except ValueError:
                issues.append(Issue("Parametres", None, "valeur", "ERROR", f"Date illisible pour {key}.",
                                    data.params[key]))
    parity = strip_accents(data.params.get("semestre_parite", "IMPAIR")).upper()
    if parity not in ("IMPAIR", "PAIR"):
        issues.append(Issue("Parametres", None, "valeur", "ERROR", "semestre_parite doit valoir IMPAIR ou PAIR.",
                            parity))

    for r in rows("Grilles"):
        code, index, span = r.code("code_grille", True), r.integer("index", True, 1, 20), r.interval()
        half = r.text("demi_journee", True).upper()
        if half and half not in ("AM", "PM"):
            r.error("demi_journee", "AM ou PM attendu.", half)
        if r.ok and code and index and span:
            slots = data.grids.setdefault(code, [])
            if any(s["index"] == index for s in slots):
                r.error("index", "Index de créneau en double.", index)
            elif any(s["start"] < span[1] and span[0] < s["end"] for s in slots):
                r.error("debut", "Deux créneaux de la même grille se chevauchent.")
            else:
                slots.append({"index": index, "start": span[0], "end": span[1], "half_day": half,
                              "is_midday": r.boolean("est_midi")})
    grid_codes = known.grids | set(data.grids)

    for r in rows("Departements"):
        code = r.code("code", True)
        unique(r, data.departments, code, {"name": r.text("nom", True)})
    departments = known.departments | set(data.departments)

    for r in rows("Filieres"):
        code, name = r.code("code", True), r.text("nom", True)
        level = r.text("niveau", True).upper()
        if level and level not in ("LICENCE", "MASTER"):
            r.error("niveau", "LICENCE ou MASTER attendu.", level)
        department = r.code("departement")
        r.ref("departement", department, departments, "Département")
        color = r.text("couleur") or "#64748B"
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            r.warn("couleur", "Couleur invalide, remplacée par le gris.", color)
            color = "#64748B"
        unique(r, data.programs, code, {"name": name, "level": level, "department": department, "color": color})
    programs = known.programs | set(data.programs)

    for r in rows("Promotions"):
        code, name, program = r.code("code", True), r.text("nom", True), r.code("filiere")
        semester = r.integer("semestre", True, 1, 6)
        headcount = r.integer("effectif", lo=1, hi=2000)
        grid = r.code("grille", True)
        r.ref("filiere", program, programs, "Filière")
        r.ref("grille", grid, grid_codes, "Grille")
        common = r.boolean("tronc_commun")
        if not program and not common:
            r.warn("filiere", "Promotion sans filière et non marquée tronc commun.")
        if headcount is None and r.ok:
            r.warn("effectif", f"Effectif absent : {DEFAULT_HEADCOUNT} par défaut (capacité des salles non vérifiée).")
        unique(r, data.promotions, code, {
            "name": name, "program": program, "semester": semester, "grid": grid, "common": common,
            "headcount": headcount or DEFAULT_HEADCOUNT, "estimated": headcount is None,
            "attached": r.codes("filieres_alimentees"), "max_per_day": r.integer("max_creneaux_jour", lo=1, hi=8)})
    promotions = dict(known.promotions) | {c: p["grid"] for c, p in data.promotions.items()}

    for r in rows("Groupes"):
        promo, code = r.code("promotion", True), r.code("code", True)
        r.ref("promotion", promo, promotions, "Promotion")
        unique(r, data.groups, (promo, code), {"headcount": r.integer("effectif", lo=1, hi=2000)})
    groups = known.groups | set(data.groups)
    groups_of: dict[str, list[str]] = defaultdict(list)
    for promo, code in sorted(groups):
        groups_of[promo].append(code)
    for promo, record in data.promotions.items():
        counts = [data.groups[(promo, g)]["headcount"] for g in groups_of[promo] if (promo, g) in data.groups]
        if counts and all(counts) and not record["estimated"]:
            total = sum(counts)
            if abs(total - record["headcount"]) > 0.1 * record["headcount"]:
                issues.append(Issue("Groupes", None, "effectif", "WARNING",
                                    f"{promo} : les groupes totalisent {total} pour un effectif de {record['headcount']}."))

    successors: dict[str, set[str]] = defaultdict(set)
    for r in rows("Liens_Parcours"):
        a, b = r.code("de_promotion", True), r.code("vers_promotion", True)
        r.ref("de_promotion", a, promotions, "Promotion")
        r.ref("vers_promotion", b, promotions, "Promotion")
        if not r.ok:
            continue
        frontier, seen = [b], set()
        while frontier:
            node = frontier.pop()
            seen.add(node)
            frontier.extend(successors[node] - seen)
        if a in seen:
            r.error("vers_promotion", "Ce lien crée un cycle de parcours.", f"{a} → {b}")
        else:
            successors[a].add(b)
            data.links.append((a, b))

    for r in rows("Enseignants"):
        code, last = r.code("code", True), r.text("nom", True)
        email = r.text("email")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            r.error("email", "Adresse e-mail invalide.", email)
        department = r.code("departement")
        r.ref("departement", department, departments, "Département")
        unique(r, data.teachers, code, {
            "title": r.text("titre") or "Pr.", "last_name": last, "first_name": r.text("prenom"),
            "email": email or None, "department": department,
            "seniority_years": r.integer("anciennete_annees", lo=0, hi=60),
            "priority": r.integer("priorite", lo=1, hi=5),
            "max_slots_per_day": r.integer("max_creneaux_jour", lo=1, hi=8),
            "max_slots_per_week": r.integer("max_creneaux_semaine", lo=1, hi=60),
            "is_external": r.boolean("vacataire")})
    teachers = known.teachers | set(data.teachers)

    for r in rows("Indisponibilites"):
        teacher, day, span = r.code("enseignant", True), r.day("jour"), r.interval()
        r.ref("enseignant", teacher, teachers, "Enseignant")
        if r.ok and span:
            data.unavailabilities.append({"teacher": teacher, "day": day, "start": span[0], "end": span[1],
                                          "reason": r.text("motif") or None})

    for r in rows("Preferences"):
        teacher, kind = r.code("enseignant", True), r.text("type", True).upper()
        r.ref("enseignant", teacher, teachers, "Enseignant")
        if kind and kind not in PREFERENCE_KINDS:
            r.error("type", "Type de préférence inconnu.", kind, suggest(kind, PREFERENCE_KINDS))
        day = r.day("jour", required=kind.startswith("JOUR"))
        slot = r.integer("creneau_index", required=kind.startswith("CRENEAU"), lo=1, hi=20)
        if r.ok:
            data.preferences.append({"teacher": teacher, "kind": PREFERENCE_KINDS[kind], "day": day, "slot": slot,
                                     "strict": r.boolean("strict")})

    for r in rows("Salles"):
        code, name, kind = r.code("code", True), r.text("nom", True), r.code("type", True)
        r.ref("type", kind, ROOM_TYPE_NAMES, "Type de salle")
        capacity = r.integer("capacite", lo=1, hi=5000)
        if capacity is None and r.ok:
            r.warn("capacite", f"Capacité absente : {CAPACITY_DEFAULTS.get(kind, 40)} par défaut.")
        unique(r, data.rooms, code, {
            "name": name, "type": kind, "capacity": capacity or CAPACITY_DEFAULTS.get(kind, 40),
            "estimated": capacity is None,
            "equipment": [e.strip().lower() for e in r.text("equipements").split(";") if e.strip()],
            "exam": r.boolean("salle_examen"), "shared": r.boolean("partagee_pole", True),
            "active": r.boolean("active", True)})
    rooms = known.rooms | set(data.rooms)

    for sheet, target in (("Dispo_Salles", data.availabilities), ("Reservations_Externes", data.reservations)):
        for r in rows(sheet):
            room, day, span = r.code("salle", True), r.day("jour"), r.interval()
            r.ref("salle", room, rooms, "Salle")
            if not r.ok or not span:
                continue
            record = {"room": room, "day": day, "start": span[0], "end": span[1]}
            if sheet == "Dispo_Salles":
                status = strip_accents(r.text("statut", True)).upper()
                record["kind"] = "OPEN" if status == "OUVERTE" else "CLOSED"
                if status not in ("OUVERTE", "FERMEE"):
                    r.error("statut", "OUVERTE ou FERMEE attendu.", status)
                    continue
            else:
                record["owner"] = r.text("occupant", True)
            target.append(record)

    for r in rows("Modules"):
        promo, code = r.code("promotion", True), r.code("code", True)
        r.ref("promotion", promo, promotions, "Promotion")
        coordinator = r.code("coordinateur")
        r.ref("coordinateur", coordinator, teachers, "Enseignant")
        unique(r, data.modules, (promo, code), {
            "name": r.text("intitule", True), "coordinator": coordinator, "has_repeaters": r.boolean("redoublants"),
            "hours_cm": r.integer("h_cm"), "hours_td": r.integer("h_td"), "hours_tp": r.integer("h_tp")})
    modules = known.modules | set(data.modules)

    shared: dict[str, tuple[tuple[Any, ...], int]] = {}
    for r in rows("Besoins_Seances"):
        promo, module = r.code("promotion", True), r.code("module", True)
        kind = r.code("type", True).replace("/", "_")
        r.ref("promotion", promo, promotions, "Promotion")
        if r.ok and (promo, module) not in modules:
            r.error("module", f"Module « {module} » introuvable pour {promo}.", module,
                    suggest(module, [c for p, c in modules if p == promo]))
        if kind and kind not in KINDS:
            r.error("type", "Type de séance inconnu.", kind, suggest(kind, KINDS))
        audience_text = r.text("audience", True).upper().replace(" ", "")
        audience = ["PROMO"] if audience_text == "PROMO" else [a for a in re.split(r"[+;,&]", audience_text) if a]
        if promo in promotions:
            for group in audience:
                if group != "PROMO" and (promo, group) not in groups:
                    r.error("audience", f"Groupe « {group} » inexistant pour {promo}.", group,
                            suggest(group, [*groups_of[promo], "PROMO"]))
        teacher_list = r.codes("enseignants")
        for code in teacher_list:
            r.ref("enseignants", code, teachers, "Enseignant")
        if not teacher_list:
            r.warn("enseignants", "Aucun enseignant : la séance sera placée sans contrôle enseignant.")
        per_week = r.integer("nb_par_semaine", True, 1, 12)
        duration = r.integer("duree_creneaux", True, 1, 3)
        types = r.codes("types_salle_acceptes")
        for code in types:
            r.ref("types_salle_acceptes", code, ROOM_TYPE_NAMES, "Type de salle")
        if not types:
            r.error("types_salle_acceptes", "Au moins un type de salle est obligatoire.")
        fixed, preferred = r.code("salle_imposee"), r.code("salle_preferee")
        r.ref("salle_imposee", fixed, rooms, "Salle")
        if preferred and preferred not in rooms:
            r.warn("salle_preferee", f"Salle « {preferred} » inconnue, préférence ignorée. Ajoutez-la à la feuille Salles.",
                   preferred, suggest(preferred, rooms))
            preferred = ""
        sharing = r.code("cle_mutualisation")
        if sharing and r.ok:
            signature = (kind, tuple(sorted(teacher_list)), duration, promotions.get(promo), per_week)
            if sharing in shared and shared[sharing][0] != signature:
                r.error("cle_mutualisation",
                        f"Mutualisation incohérente avec la ligne {shared[sharing][1]} : type, enseignant, durée, "
                        "grille et nombre par semaine doivent être identiques.", sharing)
            shared.setdefault(sharing, (signature, r.number))
        if r.ok:
            data.requirements.append({
                "promotion": promo, "module": module, "kind": kind, "audience": audience, "teachers": teacher_list,
                "per_week": per_week, "duration": duration, "types": types, "fixed": fixed, "preferred": preferred,
                "equipment": [e.strip().lower() for e in r.text("equipements_requis").split(";") if e.strip()],
                "rotation": r.boolean("rotation"), "rotation_groups": r.codes("groupes_rotation"),
                "sharing_key": sharing or None, "start_week": r.integer("semaine_debut", lo=1, hi=30) or 1})

    for r in rows("Seances_Verrouillees"):
        promo, module, kind = r.code("promotion", True), r.code("module", True), r.code("type", True)
        day, start, room = r.day("jour"), r.time("debut"), r.code("salle")
        r.ref("salle", room, rooms, "Salle")
        if r.ok:
            data.locks.append({"promotion": promo, "module": module, "kind": kind,
                               "audience": r.text("audience", True).upper().replace(" ", ""),
                               "day": day, "start": start, "room": room})
    return data, issues


# --------------------------------------------------------------------------- diff / commit
def diff(db: Session, data: Dataset, term_id: str | None) -> dict[str, dict[str, int]]:
    """Creations / updates / entities absent from the file, per entity."""
    known = known_codes(db, term_id)

    def compare(new: set[Any], old: Any) -> dict[str, int]:
        old_set = set(old)
        return {"created": len(new - old_set), "updated": len(new & old_set), "absent": len(old_set - new)}

    result = {
        "Filières": compare(set(data.programs), known.programs),
        "Promotions": compare(set(data.promotions), known.promotions),
        "Groupes": compare(set(data.groups), known.groups),
        "Enseignants": compare(set(data.teachers), known.teachers),
        "Salles": compare(set(data.rooms), known.rooms),
        "Modules": compare(set(data.modules), known.modules),
    }
    old_requirements = len(list(db.scalars(
        select(m.SessionRequirement.id).join(m.Module).join(m.Promotion).where(m.Promotion.term_id == term_id))))
    new = len(data.requirements)
    result["Besoins en séances"] = {"created": max(0, new - old_requirements), "updated": min(new, old_requirements),
                                    "absent": max(0, old_requirements - new)}
    result["Réservations du pôle"] = {"created": len(data.reservations), "updated": 0, "absent": 0}
    return result


def resolve_term(db: Session, params: dict[str, str]) -> m.Term:
    """Find or create the academic year and term named by the Parametres sheet."""
    year_code = params.get("annee") or f"{date.today().year}-{date.today().year + 1}"
    parity = "EVEN" if strip_accents(params.get("semestre_parite", "")).upper() == "PAIR" else "ODD"
    start = date.fromisoformat(params["date_debut"]) if params.get("date_debut") else None
    end = date.fromisoformat(params["date_fin"]) if params.get("date_fin") else None
    year = db.scalar(select(m.AcademicYear).where(m.AcademicYear.code == year_code))
    if not year:
        year = m.AcademicYear(code=year_code, start_date=start, end_date=end)
        db.add(year)
        db.flush()
    term = db.scalar(select(m.Term).where(m.Term.academic_year_id == year.id, m.Term.parity == parity))
    if not term:
        term = m.Term(academic_year=year, parity=parity, start_date=start, end_date=end, holidays=[])
        db.add(term)
    term.start_date, term.end_date = start or term.start_date, end or term.end_date
    db.flush()
    return term


def _upsert(db: Session, model: type, existing: dict[Any, Any], key: Any, values: Fields) -> Any:
    obj = existing.get(key)
    if obj is None:
        obj = model(**values)
        db.add(obj)
        existing[key] = obj
    else:
        for name, value in values.items():
            setattr(obj, name, value)
    return obj


def _by_code(db: Session, model: Any) -> dict[str, Any]:
    return {row.code: row for row in db.scalars(select(model))}


def ensure_room_types(db: Session) -> dict[str, m.RoomType]:
    types = _by_code(db, m.RoomType)
    for code, name in ROOM_TYPE_NAMES.items():
        if code not in types:
            _upsert(db, m.RoomType, types, code, {"code": code, "name": name})
    db.flush()
    return types


def commit(db: Session, data: Dataset, mode: str = "MERGE") -> str:
    """Apply a validated dataset. Returns the term id. The caller commits the transaction."""
    term = resolve_term(db, data.params)
    room_types = ensure_room_types(db)

    grids = _by_code(db, m.TimeGrid)
    for code, slots in data.grids.items():
        name = "Licence" if code == "LICENCE" else code.replace("_", " ").title()
        grid = _upsert(db, m.TimeGrid, grids, code, {"code": code, "name": name})
        db.flush()
        current = {s.index: s for s in grid.slots}
        for slot in slots:
            values = {"index": slot["index"], "start_minute": slot["start"], "end_minute": slot["end"],
                      "half_day": slot["half_day"], "is_midday": slot["is_midday"],
                      "label": f"{slot['start'] // 60:02d}H{slot['start'] % 60:02d}-{slot['end'] // 60:02d}H{slot['end'] % 60:02d}"}
            if slot["index"] in current:
                for k, v in values.items():
                    setattr(current[slot["index"]], k, v)
            else:
                grid.slots.append(m.TimeSlot(**values))
    db.flush()

    departments = _by_code(db, m.Department)
    for code, d in data.departments.items():
        _upsert(db, m.Department, departments, code, {"code": code, "name": d["name"]})
    db.flush()
    programs = _by_code(db, m.Program)
    for code, p in data.programs.items():
        _upsert(db, m.Program, programs, code, {
            "code": code, "name": p["name"], "level": p["level"], "color_hex": p["color"],
            "department_id": departments[p["department"]].id if p["department"] else None})
    db.flush()

    promotions = {p.code: p for p in db.scalars(select(m.Promotion).where(m.Promotion.term_id == term.id))}
    for code, p in data.promotions.items():
        _upsert(db, m.Promotion, promotions, code, {
            "code": code, "name": p["name"], "term_id": term.id, "semester_number": p["semester"],
            "program_id": programs[p["program"]].id if p["program"] else None, "headcount": p["headcount"],
            "headcount_estimated": p["estimated"], "time_grid_id": grids[p["grid"]].id,
            "is_common_core": p["common"], "attached_programs": p["attached"],
            "max_slots_per_day": p["max_per_day"]})
    db.flush()

    promo_ids = {p.id: c for c, p in promotions.items()}
    groups = {(promo_ids[g.promotion_id], g.code): g
              for g in db.scalars(select(m.StudentGroup).where(m.StudentGroup.promotion_id.in_(list(promo_ids))))}
    for code, promo in promotions.items():
        _upsert(db, m.StudentGroup, groups, (code, "PROMO"), {
            "promotion_id": promo.id, "code": "PROMO", "name": f"{code} (promotion entière)",
            "headcount": promo.headcount, "is_whole_promotion": True})
    for (promo_code, code), group in data.groups.items():
        _upsert(db, m.StudentGroup, groups, (promo_code, code), {
            "promotion_id": promotions[promo_code].id, "code": code, "name": f"{promo_code}-{code}",
            "headcount": group["headcount"], "is_whole_promotion": False})
    db.flush()

    if data.links or "Liens_Parcours" in data.sheets:
        links = {(x.from_promotion_id, x.to_promotion_id)
                 for x in db.scalars(select(m.PathwayLink))}
        for source, target in data.links:
            pair = (promotions[source].id, promotions[target].id)
            if pair not in links:
                db.add(m.PathwayLink(from_promotion_id=pair[0], to_promotion_id=pair[1]))
                links.add(pair)

    teachers = _by_code(db, m.Teacher)
    for code, t in data.teachers.items():
        values = {k: v for k, v in t.items() if k != "department"}
        values["department_id"] = departments[t["department"]].id if t["department"] else None
        _upsert(db, m.Teacher, teachers, code, {"code": code, **values})
    db.flush()
    for sheet, model in (("Indisponibilites", m.TeacherUnavailability), ("Preferences", m.TeacherPreference)):
        records = data.unavailabilities if sheet == "Indisponibilites" else data.preferences
        affected = {r["teacher"] for r in records}
        if affected:
            db.execute(delete(model).where(model.teacher_id.in_([teachers[c].id for c in affected])))
        for r in records:
            if model is m.TeacherUnavailability:
                db.add(model(teacher_id=teachers[r["teacher"]].id, day=r["day"], start_minute=r["start"],
                             end_minute=r["end"], reason=r["reason"]))
            else:
                db.add(model(teacher_id=teachers[r["teacher"]].id, kind=r["kind"], day=r["day"],
                             slot_index=r["slot"], strict=r["strict"]))

    rooms = _by_code(db, m.Room)
    for code, r in data.rooms.items():
        _upsert(db, m.Room, rooms, code, {
            "code": code, "name": r["name"], "room_type_id": room_types[r["type"]].id, "capacity": r["capacity"],
            "capacity_estimated": r["estimated"], "equipment": r["equipment"], "is_exam_room": r["exam"],
            "shared_with_pole": r["shared"], "active": r["active"]})
    db.flush()
    if data.availabilities:
        db.execute(delete(m.RoomAvailability).where(
            m.RoomAvailability.room_id.in_([rooms[a["room"]].id for a in data.availabilities])))
        for a in data.availabilities:
            db.add(m.RoomAvailability(room_id=rooms[a["room"]].id, day=a["day"], start_minute=a["start"],
                                      end_minute=a["end"], kind=a["kind"]))
    if data.reservations or (mode == "REPLACE" and "Reservations_Externes" in data.sheets):
        db.execute(delete(m.ExternalReservation).where(
            m.ExternalReservation.term_id == term.id, m.ExternalReservation.source == "POLE_IMPORT"))
        for r in data.reservations:
            db.add(m.ExternalReservation(room_id=rooms[r["room"]].id, term_id=term.id, day=r["day"],
                                         start_minute=r["start"], end_minute=r["end"], owner_label=r["owner"],
                                         source="POLE_IMPORT"))

    modules = {(promo_ids.get(x.promotion_id) or "", x.code): x
               for x in db.scalars(select(m.Module).where(m.Module.promotion_id.in_([p.id for p in promotions.values()])))}
    for (promo_code, code), module in data.modules.items():
        _upsert(db, m.Module, modules, (promo_code, code), {
            "promotion_id": promotions[promo_code].id, "code": code, "name": module["name"],
            "has_repeaters": module["has_repeaters"], "hours_cm": module["hours_cm"], "hours_td": module["hours_td"],
            "hours_tp": module["hours_tp"],
            "coordinator_teacher_id": teachers[module["coordinator"]].id if module["coordinator"] else None})
    db.flush()

    if "Besoins_Seances" in data.sheets:
        _commit_requirements(db, data, mode, modules, groups, teachers, rooms, room_types)
    db.flush()
    return term.id


def _requirement_key(module_id: str, kind: str, group_ids: list[str]) -> tuple[str, str, tuple[str, ...]]:
    return (module_id, kind, tuple(sorted(group_ids)))


def _commit_requirements(
    db: Session, data: Dataset, mode: str, modules: dict[tuple[str, str], Any], groups: dict[tuple[str, str], Any],
    teachers: dict[str, Any], rooms: dict[str, Any], room_types: dict[str, Any],
) -> None:
    module_ids = [x.id for x in modules.values()]
    existing: dict[tuple[str, str, tuple[str, ...]], list[m.SessionRequirement]] = defaultdict(list)
    for req in db.scalars(select(m.SessionRequirement).where(m.SessionRequirement.module_id.in_(module_ids))
                          .order_by(m.SessionRequirement.created_at, m.SessionRequirement.id)):
        existing[_requirement_key(req.module_id, req.kind, [g.id for g in req.audience])].append(req)

    seen: Counter[tuple[str, str, tuple[str, ...]]] = Counter()
    touched_modules = set()
    for r in data.requirements:
        module = modules[(r["promotion"], r["module"])]
        touched_modules.add(module.id)
        audience = [groups[(r["promotion"], g)] for g in r["audience"]]
        key = _requirement_key(module.id, r["kind"], [g.id for g in audience])
        position = seen[key]
        seen[key] += 1
        if position < len(existing[key]):
            req = existing[key][position]
        else:
            req = m.SessionRequirement(module_id=module.id, module=module, kind=r["kind"])
            db.add(req)
        req.sessions_per_week, req.duration_slots = r["per_week"], r["duration"]
        req.start_week, req.sharing_key = r["start_week"], r["sharing_key"]
        req.required_equipment = r["equipment"]
        req.fixed_room_id = rooms[r["fixed"]].id if r["fixed"] else None
        req.preferred_room_id = rooms[r["preferred"]].id if r["preferred"] else None
        req.is_rotation, req.rotation_groups = r["rotation"], r["rotation_groups"]
        req.audience = audience
        req.room_types = [room_types[c] for c in r["types"]]
        current = {t.teacher_id: t for t in req.teachers}
        wanted = list(dict.fromkeys(r["teachers"]))
        req.teachers = [current.get(teachers[c].id) or m.RequirementTeacher(
            teacher_id=teachers[c].id, role="MAIN" if i == 0 else "CO") for i, c in enumerate(wanted)]

    # Requirements of an imported module that are no longer in the file are removed.
    for key, reqs in existing.items():
        for req in reqs[seen[key]:]:
            if req.module_id in touched_modules or mode == "REPLACE":
                db.delete(req)


def apply_locks(db: Session, data: Dataset, term_id: str) -> int:
    """Pre-placements (sheet Seances_Verrouillees) stored on a draft version with locked assignments."""
    if not data.locks:
        return 0
    from app.services.expander import audience_label, expand_sessions

    expand_sessions(db, term_id)
    version = m.TimetableVersion(term_id=term_id, name="Pré-placements importés", status="DRAFT")
    db.add(version)
    db.flush()
    grids = {g.id: g for g in db.scalars(select(m.TimeGrid))}
    rooms = {r.code: r.id for r in db.scalars(select(m.Room))}
    sessions = list(db.scalars(select(m.Session).where(m.Session.term_id == term_id)))
    used: set[str] = set()
    for lock in data.locks:
        for s in sessions:
            req = s.requirement
            promo = req.module.promotion
            if (s.id in used or promo.code != lock["promotion"] or req.module.code != lock["module"]
                    or req.kind != lock["kind"] or audience_label(req) != lock["audience"]):
                continue
            slot = next((x for x in grids[promo.time_grid_id].slots if x.start_minute == lock["start"]), None)
            if slot:
                used.add(s.id)
                db.add(m.Assignment(version_id=version.id, session_id=s.id, day=lock["day"], slot_index=slot.index,
                                    room_id=rooms.get(lock["room"]), locked=True, source="IMPORT"))
            break
    return len(used)
