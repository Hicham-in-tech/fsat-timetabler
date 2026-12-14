"""Import of the pole-wide room reservation dashboard (port of scripts/parse_pole.py).

Layout: two blocks (morning, afternoon). First row of a block: room names (merged cells),
second row: time sub-columns, then one row per day.
"""

import csv
import io
import re
from dataclasses import dataclass
from pathlib import PurePath

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.domain.time_grid import DAY_ABBR_FR
from app.importers.common import Issue, slug, strip_accents
from app.importers.excel_template import CAPACITY_DEFAULTS, ensure_room_types

FSAT_PREFIXES = ("GI", "BBE", "CACQ", "SIE", "EEIA", "BDIA", "TC-PC", "TC-CH", "MACQ")


@dataclass(frozen=True)
class Occupation:
    day: str
    start: int
    end: int
    room_code: str
    occupant: str
    owner: str  # FSAT | EXTERNE | MIXTE
    row: int


@dataclass(frozen=True)
class PoleRoom:
    code: str
    name: str
    type_code: str
    is_exam_room: bool


def _norm_room(name: str) -> str:
    name = re.sub(r"\s+", " ", name.replace(" Vide", "").replace("+DS", "")).strip()
    return re.sub(r"^S TD", "Salle TD", name)


def _room_type(name: str) -> str:
    n = name.lower()
    for marker, code in (("amphi", "AMPHI"), ("info", "SALLE_INFO"), ("labo", "LABO"), ("tp", "SALLE_TP"),
                         ("atelier", "ATELIER")):
        if marker in n:
            return code
    return "SALLE_TD"


def _read_rows(content: bytes, filename: str) -> list[list[str]]:
    if PurePath(filename).suffix.lower() == ".csv":
        return list(csv.reader(io.StringIO(content.decode("utf-8-sig", errors="replace"))))
    ws = load_workbook(io.BytesIO(content), data_only=True).worksheets[0]
    return [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]


def parse(
    content: bytes, filename: str, fsat_prefixes: tuple[str, ...] = FSAT_PREFIXES
) -> tuple[dict[str, PoleRoom], list[Occupation], list[Issue]]:
    """Return (rooms, occupations, issues)."""
    try:
        rows = _read_rows(content, filename)
    except Exception as exc:
        return {}, [], [Issue("Pôle", None, None, "ERROR", f"Fichier illisible : {exc}")]
    fsat = re.compile(r"^(" + "|".join(map(re.escape, fsat_prefixes)) + ")", re.I)
    rooms: dict[str, PoleRoom] = {}
    occupations: list[Occupation] = []
    issues: list[Issue] = []
    slot_pattern = re.compile(r"(\d{1,2})H\s*[-_]\s*(\d{1,2})H", re.I)
    headers = [i for i, r in enumerate(rows) if sum(bool(slot_pattern.search(c)) for c in r) >= 4]
    for slot_row in headers:
        if slot_row == 0:
            continue
        names, slots = rows[slot_row - 1], rows[slot_row]
        columns, current = [], ""
        for c in range(1, len(slots)):
            if c < len(names) and names[c].strip():
                current = names[c].strip()
            match = slot_pattern.search(slots[c])
            if current and match:
                columns.append((current, c, int(match.group(1)) * 60, int(match.group(2)) * 60))
        for raw_name, *_ in columns:
            name = _norm_room(raw_name)
            code = slug(name)
            exam = "+DS" in raw_name or (code in rooms and rooms[code].is_exam_room)
            rooms[code] = PoleRoom(code, name, _room_type(name), exam)
        for number in range(slot_row + 1, len(rows)):
            row = rows[number]
            day = strip_accents(row[0].strip() if row else "").upper()[:3]
            if day not in DAY_ABBR_FR:
                break
            for raw_name, c, start, end in columns:
                value = row[c].strip() if c < len(row) else ""
                if not value:
                    continue
                owners = [o.strip() for o in value.split("/")]
                mine = [o for o in owners if fsat.match(o)]
                owner = "FSAT" if len(mine) == len(owners) else ("MIXTE" if mine else "EXTERNE")
                occupations.append(Occupation(DAY_ABBR_FR[day], start, end, slug(_norm_room(raw_name)), value,
                                              owner, number + 1))
    if not occupations:
        issues.append(Issue("Pôle", None, None, "ERROR",
                            "Aucun créneau reconnu : le format attendu est celui du tableau de bord du pôle."))
    return rooms, occupations, issues


def commit(db: Session, term_id: str, rooms: dict[str, PoleRoom], occupations: list[Occupation]) -> dict[str, int]:
    """Replace the pole-imported reservations of a term; FSAT cells are not reservations."""
    types = ensure_room_types(db)
    existing = {r.code: r for r in db.scalars(select(m.Room))}
    created = 0
    for code, room in rooms.items():
        if code not in existing:
            existing[code] = m.Room(code=code, name=room.name, room_type_id=types[room.type_code].id,
                                    capacity=CAPACITY_DEFAULTS[room.type_code], capacity_estimated=True,
                                    equipment=[], is_exam_room=room.is_exam_room)
            db.add(existing[code])
            created += 1
    db.flush()
    db.execute(delete(m.ExternalReservation).where(
        m.ExternalReservation.term_id == term_id, m.ExternalReservation.source == "POLE_IMPORT"))
    external = [o for o in occupations if o.owner != "FSAT"]
    for o in external:
        db.add(m.ExternalReservation(room_id=existing[o.room_code].id, term_id=term_id, day=o.day,
                                     start_minute=o.start, end_minute=o.end, owner_label=o.occupant,
                                     source="POLE_IMPORT"))
    return {"rooms_created": created, "reservations": len(external), "fsat_cells": len(occupations) - len(external)}
