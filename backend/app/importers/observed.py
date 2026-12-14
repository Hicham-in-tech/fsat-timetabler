"""Import of an observed (hand-made) timetable CSV as a DRAFT version, to audit or warm-start."""

import csv
import io
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.domain.time_grid import DAY_ABBR_FR, parse_time
from app.importers.common import Issue, room_codes, slug, strip_accents, teacher_codes
from app.services.expander import audience_label, expand_sessions

COLUMNS = ("promotion", "jour", "debut", "type", "intitule", "audience", "salle", "enseignant")


def _module_code(row: dict[str, str]) -> str:
    if row["type"] == "TPS" or (row["type"] == "TP" and not row["enseignant"]):
        return "TP"
    title = re.sub(r"\s+", " ", row["intitule"]).strip(" .") or "(à préciser)"
    return row.get("code_module") or "X_" + slug(title)[:18].strip("_")


def _audience(raw: str) -> str:
    if not raw or raw == "Promo" or re.search(r"rotation|G1\.\.", raw):
        return "PROMO"
    return raw.replace("Grp", "G").replace("Gr", "G").replace(" & ", "+").replace(" ", "").upper()


def parse(content: bytes) -> tuple[list[tuple[int, dict[str, str]]], list[Issue]]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig", errors="replace")))
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        return [], [Issue("Emploi du temps", 1, ", ".join(missing), "ERROR",
                          f"Colonnes absentes : {', '.join(missing)}.")]
    return [(i, {k: (v or "").strip() for k, v in row.items() if k}) for i, row in enumerate(reader, 2)], []


def commit(
    db: Session, term_id: str, rows: list[tuple[int, dict[str, str]]], name: str
) -> tuple[m.TimetableVersion, list[Issue]]:
    """Match each observed row to a session and create a DRAFT version. Returns (version, issues)."""
    expand_sessions(db, term_id)
    sessions = list(db.scalars(select(m.Session).where(m.Session.term_id == term_id)
                               .order_by(m.Session.requirement_id, m.Session.occurrence_index)))
    shared: dict[str, list[m.SessionRequirement]] = defaultdict(list)
    for req in db.scalars(select(m.SessionRequirement).where(m.SessionRequirement.sharing_key.is_not(None))):
        shared[str(req.sharing_key)].append(req)

    index: dict[tuple[str, ...], list[m.Session]] = defaultdict(list)
    for s in sessions:
        req = s.requirement
        for r in shared.get(req.sharing_key or "", [req]):
            index[(r.module.promotion.code, r.module.code, r.kind, audience_label(r))].append(s)

    grids = {g.id: g for g in db.scalars(select(m.TimeGrid))}
    promos = {p.code: p for p in db.scalars(select(m.Promotion).where(m.Promotion.term_id == term_id))}
    rooms = {r.code: r.id for r in db.scalars(select(m.Room))}
    teachers = {t.id: t.code for t in db.scalars(select(m.Teacher))}

    version = m.TimetableVersion(term_id=term_id, name=name, status="DRAFT")
    db.add(version)
    db.flush()
    placed: dict[str, tuple[str, int]] = {}
    taken: set[tuple[str, str]] = set()  # (promotion, session) already used by a row of that promotion
    issues: list[Issue] = []
    for number, row in rows:
        def warn(column: str, message: str, value: str, number: int = number) -> None:
            issues.append(Issue("Emploi du temps", number, column, "WARNING", message, value))

        promo = promos.get(row["promotion"].upper())
        day = DAY_ABBR_FR.get(strip_accents(row["jour"]).upper()[:3])
        if not promo or not day:
            warn("promotion", "Promotion ou jour inconnu.", f"{row['promotion']} {row['jour']}")
            continue
        start = parse_time(row["debut"])
        slot = next((x for x in grids[promo.time_grid_id].slots if x.start_minute == start), None)
        if not slot:
            warn("debut", "Heure hors grille.", row["debut"])
            continue
        kind = row["type"].replace("/", "_").replace("TPS", "TP")
        key = (promo.code, _module_code(row), kind, _audience(row["audience"]))
        candidates = [s for s in index.get(key, []) if (promo.code, s.id) not in taken]
        wanted = set(teacher_codes(row["enseignant"]))
        candidates.sort(key=lambda s: (
            s.id in placed and placed[s.id] != (day, slot.index),
            not wanted & {teachers[t.teacher_id] for t in s.requirement.teachers},
        ))
        if not candidates:
            warn("intitule", "Aucun besoin en séance correspondant.", " ".join(key))
            continue
        session = candidates[0]
        taken.add((promo.code, session.id))
        if session.id in placed:
            if placed[session.id] != (day, slot.index):
                warn("jour", "Séance mutualisée placée à deux moments différents.", session.label)
            continue
        room = next((rooms[c] for c in room_codes(row["salle"]) if c in rooms), None)
        if row["salle"] and not room:
            warn("salle", "Salle inconnue.", row["salle"])
        placed[session.id] = (day, slot.index)
        db.add(m.Assignment(version_id=version.id, session_id=session.id, day=day, slot_index=slot.index,
                            room_id=room, source="IMPORT"))
    db.flush()
    return version, issues
