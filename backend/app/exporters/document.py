"""Format-independent description of the printable documents, built from a timetable version."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app import models as m
from app.db.base import FSAT_ID
from app.domain.problem import Placement, Problem
from app.domain.time_grid import DAY_FR, overlaps
from app.services import versions


@dataclass(frozen=True)
class Entry:
    title: str
    lines: tuple[str, ...]
    kind: str  # CM | TD | TP | EXT


@dataclass(frozen=True)
class Block:
    """A cell of the grid: one row (day), ``span`` consecutive columns."""

    column: int
    span: int
    entries: tuple[Entry, ...]


@dataclass
class Page:
    """Either a weekly grid (``columns`` + ``rows``) or a flat table (``headers`` + ``table``)."""

    name: str  # sheet / file name stem
    corner: str
    title: str
    right: tuple[str, ...]
    columns: list[tuple[str, bool]] = field(default_factory=list)  # (label, is midday)
    rows: list[tuple[str, list[Block]]] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    table: list[list[str]] = field(default_factory=list)
    footer: str = ""


@dataclass
class Context:
    db: Session
    version: m.TimetableVersion
    problem: Problem
    placements: dict[str, Placement]
    term: m.Term
    header_lines: list[str]
    number: int

    @property
    def year(self) -> str:
        return self.term.academic_year.code

    @property
    def draft(self) -> bool:
        return self.version.status not in ("PUBLISHED", "ARCHIVED")


def load_context(db: Session, version: m.TimetableVersion) -> Context:
    validator = versions.load_validator(db, version)
    term = db.get(m.Term, version.term_id)
    establishment = db.get(m.Establishment, FSAT_ID)
    assert term and establishment
    ordered = [v.id for v in db.query(m.TimetableVersion).filter(m.TimetableVersion.term_id == term.id)
               .order_by(m.TimetableVersion.created_at)]
    return Context(db, version, validator.problem, dict(validator.state.assignments), term,
                   establishment.header_lines, ordered.index(version.id) + 1)


def _kind(kind: str) -> str:
    return kind.split("_")[0]


def _weekly(ctx: Context, sids: list[str], grid_code: str, describe: Callable[..., Any],
            external: Sequence[Any] = ()) -> list[tuple[str, list[Block]]]:
    """Lay sessions out by day; multi-slot sessions merge cells when nothing else overlaps them."""
    grid = ctx.problem.grids[grid_code]
    rows = []
    for day in ctx.problem.days:
        items: list[tuple[int, int, Entry]] = []  # (first column, last column, entry)
        for sid in sids:
            p = ctx.placements.get(sid)
            if not p or p.day != day:
                continue
            start, end = ctx.problem.interval(sid, p)
            columns = [i for i, s in enumerate(grid.slots) if overlaps(start, end, s.start, s.end)]
            if columns:
                items.append((columns[0], columns[-1], describe(sid, p)))
        for window_day, start, end, owner in external:
            columns = [i for i, s in enumerate(grid.slots) if overlaps(start, end, s.start, s.end)]
            if window_day == day and columns:
                items.append((columns[0], columns[-1], Entry(f"Réservé — {owner}", (), "EXT")))
        items.sort(key=lambda x: (x[0], x[1], x[2].title))
        blocks: list[Block] = []
        for first, last, entry in items:
            if blocks and first < blocks[-1].column + blocks[-1].span:
                previous = blocks[-1]
                end_column = max(previous.column + previous.span - 1, last)
                blocks[-1] = Block(previous.column, end_column - previous.column + 1, (*previous.entries, entry))
            else:
                blocks.append(Block(first, last - first + 1, (entry,)))
        rows.append((DAY_FR[day].capitalize(), blocks))
    return rows


def _columns(ctx: Context, grid_code: str) -> list[tuple[str, bool]]:
    return [(s.label, s.is_midday) for s in ctx.problem.grids[grid_code].slots]


def _room(ctx: Context, p: Placement) -> str:
    return ctx.problem.rooms[p.room_id].name if p.room_id else "Salle à définir"


def _teachers(ctx: Context, sid: str) -> str:
    return " / ".join(ctx.problem.teachers[t].name for t in ctx.problem.sessions[sid].teacher_ids)


def _title(ctx: Context, sid: str) -> str:
    s = ctx.problem.sessions[sid]
    code = "" if s.module_code.startswith("X_") else f"-{s.module_code}"
    return f"{s.kind.replace('_', '/')}{code} : {s.module_name}"


def promotion_pages(ctx: Context, ids: list[str] | None = None) -> list[Page]:
    pages = []
    for pid, promo in sorted(ctx.problem.promotions.items(), key=lambda kv: kv[1].code):
        sids = list(ctx.problem.sessions_of_promotion.get(pid, ()))
        if not sids or (ids and pid not in ids):
            continue

        def describe(sid: str, p: Placement, pid: str = pid) -> Entry:
            s = ctx.problem.sessions[sid]
            mine = [ctx.problem.groups[g] for g in s.audience if ctx.problem.groups[g].promotion_id == pid]
            everyone = [g for g in ctx.problem.groups.values() if g.promotion_id == pid]
            lines = [] if len(mine) == len(everyone) else ["+".join(sorted(g.code for g in mine))]
            lines += [_room(ctx, p), _teachers(ctx, sid)]
            if s.start_week > 1:
                lines.append(f"à partir de la semaine {s.start_week}")
            return Entry(_title(ctx, sid), tuple(x for x in lines if x), _kind(s.kind))

        pages.append(Page(
            name=f"{promo.code}_S{promo.semester}", corner=promo.code, title="EMPLOI DU TEMPS",
            right=(f"Année universitaire {ctx.year}", f"SEMESTRE {promo.semester}"),
            columns=_columns(ctx, promo.grid_code),
            rows=_weekly(ctx, sids, promo.grid_code, describe), footer=promo.name))
    return pages


def teacher_pages(ctx: Context, ids: list[str] | None = None) -> list[Page]:
    pages = []
    for tid, sids in sorted(ctx.problem.sessions_of_teacher.items(), key=lambda kv: ctx.problem.teachers[kv[0]].name):
        if ids and tid not in ids:
            continue
        teacher = ctx.problem.teachers[tid]
        codes = [ctx.problem.sessions[s].grid_code for s in sids]
        grid_code = max(sorted(set(codes)), key=codes.count)
        hours: dict[str, float] = {}
        for sid in sids:
            p = ctx.placements.get(sid)
            if p:
                start, end = ctx.problem.interval(sid, p)
                key = _kind(ctx.problem.sessions[sid].kind)
                hours[key] = hours.get(key, 0) + (end - start) / 60

        def describe(sid: str, p: Placement) -> Entry:
            s = ctx.problem.sessions[sid]
            return Entry(_title(ctx, sid), (s.audience_label, _room(ctx, p)), _kind(s.kind))

        total = " · ".join(f"{k} : {v:g} h" for k, v in sorted(hours.items()))
        pages.append(Page(
            name=teacher.code, corner=teacher.name, title="EMPLOI DU TEMPS",
            right=(f"Année universitaire {ctx.year}", "Enseignant"), columns=_columns(ctx, grid_code),
            rows=_weekly(ctx, list(sids), grid_code, describe), footer=f"Volume hebdomadaire — {total}"))
    return pages


def room_pages(ctx: Context, ids: list[str] | None = None) -> list[Page]:
    grid_code = "LICENCE" if "LICENCE" in ctx.problem.grids else next(iter(ctx.problem.grids))
    pages = []
    for room in sorted(ctx.problem.rooms.values(), key=lambda r: r.name):
        sids = [s for s, p in ctx.placements.items() if p.room_id == room.id]
        if (ids and room.id not in ids) or (not ids and not sids and not room.external):
            continue

        def describe(sid: str, p: Placement) -> Entry:
            s = ctx.problem.sessions[sid]
            return Entry(_title(ctx, sid), (s.audience_label, _teachers(ctx, sid)), _kind(s.kind))

        external = [(w.day, w.start, w.end, w.label) for w in room.external]
        pages.append(Page(
            name=room.code, corner=room.name, title="OCCUPATION DE LA SALLE",
            right=(f"Année universitaire {ctx.year}", f"{room.capacity} places"),
            columns=_columns(ctx, grid_code), rows=_weekly(ctx, sids, grid_code, describe, external)))
    return pages


def calendar_pages(ctx: Context, ids: list[str] | None = None) -> list[Page]:
    start, end = ctx.term.start_date, ctx.term.end_date
    if not start or not end:
        start = date(int(ctx.year[:4]), 9, 15)
        end = start + timedelta(weeks=16)
    pages = []
    programs: dict[str, list[str]] = {}
    for pid, promo in sorted(ctx.problem.promotions.items(), key=lambda kv: kv[1].code):
        record = ctx.db.get(m.Promotion, pid)
        assert record
        if ctx.problem.sessions_of_promotion.get(pid) and (not ids or pid in ids):
            programs.setdefault(record.program.code if record.program else promo.code, []).append(pid)
    for program, pids in sorted(programs.items()):
        starts: dict[int, set[str]] = {}
        for pid in pids:
            for sid in ctx.problem.sessions_of_promotion[pid]:
                s = ctx.problem.sessions[sid]
                if s.start_week > 1:
                    starts.setdefault(s.start_week, set()).add(f"{_kind(s.kind)} {ctx.problem.promotions[pid].code}")
        table = []
        monday = start - timedelta(days=start.weekday())
        number = 0
        while monday <= end:
            saturday = monday + timedelta(days=5)
            events = [h for h in ctx.term.holidays or []
                      if date.fromisoformat(h["start"]) <= saturday and date.fromisoformat(h["end"]) >= monday]
            off = [h for h in events if h.get("type", "HOLIDAY") == "VACATION"]
            if not off:
                number += 1
            notes = [f"{h.get('label', '')}" for h in events]
            notes += [f"Début : {', '.join(sorted(starts[number]))}" for _ in [0] if number in starts and not off]
            table.append([str(number) if not off else "—", f"{monday:%d/%m/%Y}", f"{saturday:%d/%m/%Y}",
                          "; ".join(notes)])
            monday += timedelta(weeks=1)
        pages.append(Page(
            name=f"Calendrier_{program}", corner=program, title="CALENDRIER SEMESTRIEL",
            right=(f"Année universitaire {ctx.year}", "Semestre " + ("impair" if ctx.term.parity == "ODD" else "pair")),
            headers=["Semaine", "Du", "Au", "Événements"], table=table,
            footer=", ".join(ctx.problem.promotions[p].code for p in pids)))
    return pages


def quality_pages(ctx: Context) -> list[Page]:
    report = versions.score_report(ctx.db, ctx.version)
    right = (f"Année universitaire {ctx.year}", ctx.version.name)
    summary = [[r["code"], r["name_fr"], str(r["count"]), str(r["penalty"])] for r in report["by_constraint"]]
    details = [[v["code"], "Dur" if v["severity"] == "HARD" else "Souple", str(v["penalty"]), v["message_fr"]]
               for v in sorted(report["violations"], key=lambda v: (v["severity"] != "HARD", -v["penalty"]))]
    footer = f"Conflits durs : {report['hard_count']} — Pénalité souple : {report['soft_penalty']}"
    return [
        Page("Synthese", "FSAT", "RAPPORT DE QUALITÉ", right, headers=["Code", "Contrainte", "Nombre", "Pénalité"],
             table=summary, footer=footer),
        Page("Detail", "FSAT", "DÉTAIL DES VIOLATIONS", right, headers=["Code", "Type", "Pénalité", "Message"],
             table=details, footer=footer),
    ]


SCOPES: dict[str, Any] = {
    "PROMOTION": promotion_pages,
    "ALL_PROMOTIONS": promotion_pages,
    "TEACHER": teacher_pages,
    "ROOM": room_pages,
    "CALENDAR": calendar_pages,
}
