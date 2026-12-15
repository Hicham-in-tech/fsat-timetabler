"""Timetable versions: loading, scoring, moves (with server-side undo/redo), publication."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import models as m
from app.core.errors import ConflictError, NotFoundError
from app.domain.problem import Placement, Problem
from app.domain.validator import IncrementalValidator, Report
from app.services import audit
from app.services.cache import get_problem
from app.services.profiles import constraint_set, get_profile

EDITABLE = ("DRAFT", "SIMULATION")


def get_version(db: Session, version_id: str) -> m.TimetableVersion:
    version = db.get(m.TimetableVersion, version_id)
    if not version:
        raise NotFoundError("Version d'emploi du temps introuvable.")
    return version


def require_editable(version: m.TimetableVersion) -> None:
    if version.status not in EDITABLE:
        raise ConflictError("Cette version est en lecture seule. Clonez-la pour la modifier.")


def assignments_of(db: Session, version_id: str) -> dict[str, m.Assignment]:
    rows = db.scalars(select(m.Assignment).where(m.Assignment.version_id == version_id))
    return {a.session_id: a for a in rows}


def placement(a: m.Assignment) -> Placement:
    return Placement(a.day, a.slot_index, a.room_id)


def load_validator(db: Session, version: m.TimetableVersion) -> IncrementalValidator:
    problem = get_problem(db, version.term_id)
    rows = assignments_of(db, version.id)
    valid = {sid: a for sid, a in rows.items() if sid in problem.sessions
             and (a.room_id is None or a.room_id in problem.rooms)}
    return IncrementalValidator(
        problem,
        constraint_set(get_profile(db, version.profile_id)),
        {sid: placement(a) for sid, a in valid.items()},
        locked={sid: placement(a) for sid, a in valid.items() if a.locked},
    )


def refresh_summary(db: Session, version: m.TimetableVersion, validator: IncrementalValidator | None = None,
                    snapshot: bool = True) -> Report:
    db.flush()
    validator = validator or load_validator(db, version)
    report = validator.report()
    version.hard_violations = report.hard_count
    version.soft_penalty = report.soft_penalty
    version.score_total = report.soft_penalty
    version.unplaced = len(validator.problem.sessions) - len(validator.state.assignments)
    if snapshot:
        db.execute(delete(m.ViolationSnapshot).where(m.ViolationSnapshot.version_id == version.id))
        db.add_all(m.ViolationSnapshot(version_id=version.id, constraint_code=v.code, severity=v.severity,
                                       penalty=v.penalty, entities=v.as_dict()["entities"], message_fr=v.message_fr)
                   for v in report.violations)
    return report


def summary(version: m.TimetableVersion) -> dict[str, Any]:
    return {
        "id": version.id, "name": version.name, "status": version.status, "term_id": version.term_id,
        "profile_id": version.profile_id, "parent_version_id": version.parent_version_id,
        "score_total": version.score_total, "hard_violations": version.hard_violations,
        "soft_penalty": version.soft_penalty, "unplaced": version.unplaced, "created_by": version.created_by,
        "created_at": version.created_at.isoformat(), "updated_at": version.updated_at.isoformat(),
        "published_at": version.published_at.isoformat() if version.published_at else None,
    }


# --------------------------------------------------------------------------- views
def session_view(problem: Problem, sid: str, a: m.Assignment | None) -> dict[str, Any]:
    s = problem.sessions[sid]
    view: dict[str, Any] = {
        "session_id": sid, "label": s.label, "module_code": s.module_code, "module_name": s.module_name,
        "kind": s.kind, "duration": s.duration, "grid": s.grid_code, "audience": s.audience_label,
        "promotion_ids": list(s.promotion_ids),
        "promotions": [problem.promotions[p].code for p in s.promotion_ids],
        "color": problem.promotions[s.promotion_ids[0]].color,
        "teacher_ids": list(s.teacher_ids), "teachers": [problem.teachers[t].name for t in s.teacher_ids],
        "headcount": s.headcount, "start_week": s.start_week, "is_rotation": s.is_rotation,
    }
    if a:
        room = problem.rooms.get(a.room_id) if a.room_id else None
        start, end = problem.interval(sid, placement(a))
        view |= {"assignment_id": a.id, "day": a.day, "slot_index": a.slot_index, "start": start, "end": end,
                 "room_id": a.room_id, "room": room.name if room else None, "locked": a.locked, "source": a.source}
    return view


def grid_view(db: Session, version: m.TimetableVersion, promotion_id: str | None = None,
              teacher_id: str | None = None, room_id: str | None = None) -> dict[str, Any]:
    validator = load_validator(db, version)
    problem = validator.problem
    rows = assignments_of(db, version.id)
    conflicts: dict[str, list[str]] = {}
    for v in validator.report().violations:
        if v.severity == "HARD":
            for sid in v.sessions:
                conflicts.setdefault(sid, []).append(v.message_fr)

    def wanted(sid: str, a: m.Assignment | None) -> bool:
        s = problem.sessions[sid]
        return ((not promotion_id or promotion_id in s.promotion_ids)
                and (not teacher_id or teacher_id in s.teacher_ids)
                and (not room_id or bool(a and a.room_id == room_id)))

    placed: list[dict[str, Any]] = []
    unplaced: list[dict[str, Any]] = []
    for sid in problem.sessions:
        a = rows.get(sid)
        if not wanted(sid, a):
            continue
        view = session_view(problem, sid, a)
        view["conflicts"] = conflicts.get(sid, [])
        (placed if a else unplaced).append(view)
    external = []
    if room_id and room_id in problem.rooms:
        external = [{"day": w.day, "start": w.start, "end": w.end, "owner": w.label}
                    for w in problem.rooms[room_id].external]
    return {"assignments": placed, "unplaced": unplaced, "external": external}


# --------------------------------------------------------------------------- moves
def _state(a: m.Assignment | None) -> dict[str, Any] | None:
    return None if a is None else {"day": a.day, "slot_index": a.slot_index, "room_id": a.room_id,
                                   "locked": a.locked}


def _write(db: Session, version_id: str, sid: str, state: dict[str, Any] | None,
           rows: dict[str, m.Assignment]) -> None:
    a = rows.get(sid)
    if state is None:
        if a:
            db.delete(a)
            del rows[sid]
        return
    if not a:
        a = rows[sid] = m.Assignment(version_id=version_id, session_id=sid)
        db.add(a)
    a.day, a.slot_index, a.room_id, a.locked = state["day"], state["slot_index"], state["room_id"], state["locked"]
    a.source = "MANUAL"


def apply_changes(db: Session, version: m.TimetableVersion, changes: list[tuple[str, dict[str, Any] | None]],
                  label: str, user: m.User | None) -> Report:
    """Apply placements, push them on the undo stack and rescore."""
    require_editable(version)
    rows = assignments_of(db, version.id)
    log = []
    for sid, state in changes:
        log.append({"session_id": sid, "before": _state(rows.get(sid)), "after": state})
        _write(db, version.id, sid, state, rows)
    # A new move discards the redo branch.
    db.execute(delete(m.MoveLog).where(m.MoveLog.version_id == version.id, m.MoveLog.undone.is_(True)))
    position = db.scalar(select(func.max(m.MoveLog.position)).where(m.MoveLog.version_id == version.id)) or 0
    db.add(m.MoveLog(version_id=version.id, position=position + 1, label=label[:300], changes=log))
    audit.log(db, user, "timetable_version", "MOVE", version.id, after={"label": label, "changes": log})
    return refresh_summary(db, version)


def undo_redo(db: Session, version: m.TimetableVersion, redo: bool) -> tuple[str, Report]:
    require_editable(version)
    query = select(m.MoveLog).where(m.MoveLog.version_id == version.id, m.MoveLog.undone.is_(redo))
    entry = db.scalars(query.order_by(m.MoveLog.position if redo else m.MoveLog.position.desc())).first()
    if not entry:
        raise ConflictError("Rien à rétablir." if redo else "Rien à annuler.")
    rows = assignments_of(db, version.id)
    for change in entry.changes if redo else reversed(entry.changes):
        _write(db, version.id, change["session_id"], change["after" if redo else "before"], rows)
    entry.undone = not redo
    return entry.label, refresh_summary(db, version)


def history(db: Session, version_id: str) -> dict[str, int]:
    rows = list(db.scalars(select(m.MoveLog.undone).where(m.MoveLog.version_id == version_id)))
    return {"undo": rows.count(False), "redo": rows.count(True)}


# --------------------------------------------------------------------------- lifecycle
def clone(db: Session, source: m.TimetableVersion, name: str, status: str, user: m.User) -> m.TimetableVersion:
    version = m.TimetableVersion(term_id=source.term_id, name=name, status=status, parent_version_id=source.id,
                                 profile_id=source.profile_id, created_by=user.email)
    db.add(version)
    db.flush()
    for a in assignments_of(db, source.id).values():
        db.add(m.Assignment(version_id=version.id, session_id=a.session_id, day=a.day, slot_index=a.slot_index,
                            room_id=a.room_id, locked=a.locked, source=a.source))
    refresh_summary(db, version)
    audit.log(db, user, "timetable_version", "CLONE", version.id, after={"from": source.id, "name": name})
    return version


def publish(db: Session, version: m.TimetableVersion, user: m.User) -> None:
    """ENF-1: a published version never contains a hard violation."""
    if version.status == "PUBLISHED":
        raise ConflictError("Cette version est déjà publiée.")
    report = refresh_summary(db, version)
    if report.hard_count or version.unplaced:
        raise ConflictError(
            f"Publication refusée : {report.hard_count} conflit(s) dur(s), {version.unplaced} séance(s) non placée(s).",
            violations=[v.as_dict() for v in report.violations if v.severity == "HARD"][:50])
    for other in db.scalars(select(m.TimetableVersion).where(
            m.TimetableVersion.term_id == version.term_id, m.TimetableVersion.status == "PUBLISHED")):
        other.status = "ARCHIVED"
    version.status, version.published_at = "PUBLISHED", datetime.now(UTC)
    audit.log(db, user, "timetable_version", "PUBLISH", version.id, after={"name": version.name})


def compare(db: Session, a: m.TimetableVersion, b: m.TimetableVersion) -> dict[str, Any]:
    if a.term_id != b.term_id:
        raise ConflictError("On ne compare que des versions du même semestre.")
    problem = get_problem(db, a.term_id)
    rows_a, rows_b = assignments_of(db, a.id), assignments_of(db, b.id)
    moved, rooms, added, removed = [], [], [], []
    for sid in problem.sessions:
        x, y = rows_a.get(sid), rows_b.get(sid)
        if x and y:
            entry = {"session": session_view(problem, sid, y), "from": session_view(problem, sid, x),
                     "to": session_view(problem, sid, y)}
            if (x.day, x.slot_index) != (y.day, y.slot_index):
                moved.append(entry)
            elif x.room_id != y.room_id:
                rooms.append(entry)
        elif y:
            added.append(session_view(problem, sid, y))
        elif x:
            removed.append(session_view(problem, sid, x))
    return {"a": summary(a), "b": summary(b), "moved": moved, "room_changed": rooms, "added": added,
            "removed": removed, "delta": b.soft_penalty - a.soft_penalty}


def score_report(db: Session, version: m.TimetableVersion) -> dict[str, Any]:
    validator = load_validator(db, version)
    report = validator.report()
    names = {c.code: c.name_fr for c in validator.constraints}
    by_constraint = []
    for code, row in sorted(report.by_constraint().items(), key=lambda kv: (-kv[1]["hard"], -kv[1]["penalty"])):
        mine = sorted((v for v in report.violations if v.code == code), key=lambda v: -v.penalty)
        by_constraint.append({"code": code, "name_fr": names.get(code, code), **row,
                              "top": [v.as_dict() for v in mine[:10]]})
    return {"version": summary(version), "hard_count": report.hard_count, "soft_penalty": report.soft_penalty,
            "by_constraint": by_constraint, "violations": [v.as_dict() for v in report.violations]}
