"""Versions, assignments and simulator moves."""

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.core.errors import AppError, ConflictError, NotFoundError
from app.domain.constraints.base import HARD
from app.domain.problem import Placement
from app.domain.validator import IncrementalValidator
from app.services import audit, versions
from app.services.cache import get_problem
from app.services.profiles import get_profile
from app.solver.repair import repair

router = APIRouter(tags=["versions"])


class VersionIn(BaseModel):
    term_id: str
    name: str = Field(min_length=1, max_length=200)


class CloneIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    status: Literal["DRAFT", "SIMULATION"] = "DRAFT"


class PatchIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    status: Literal["DRAFT", "SIMULATION", "ARCHIVED"] | None = None


class MoveIn(BaseModel):
    session_id: str
    day: str
    slot_index: int
    room_id: str | None = None


class ApplyIn(BaseModel):
    session_id: str
    day: str | None = None  # None removes the session from the grid
    slot_index: int | None = None
    room_id: str | None = None
    force: bool = False


class RepairIn(MoveIn):
    radius: int | None = Field(None, ge=1, le=3)


class ChangeIn(BaseModel):
    session_id: str
    day: str
    slot_index: int
    room_id: str | None = None


class AcceptIn(BaseModel):
    changes: list[ChangeIn] = Field(min_length=1)


class LockIn(BaseModel):
    locked: bool


def _check_target(validator: IncrementalValidator, sid: str, day: str, slot: int, room_id: str | None) -> None:
    problem = validator.problem
    if sid not in problem.sessions:
        raise NotFoundError("Séance introuvable.")
    s = problem.sessions[sid]
    if day not in problem.days or len(problem.grid_of(sid).span(slot, s.duration)) != s.duration:
        raise AppError("Créneau inexistant pour la grille de cette séance.")
    if room_id and room_id not in problem.rooms:
        raise NotFoundError("Salle introuvable.")


def _resolve(validator: IncrementalValidator, body: MoveIn) -> Placement:
    _check_target(validator, body.session_id, body.day, body.slot_index, body.room_id)
    room = body.room_id or validator.best_room(body.session_id, body.day, body.slot_index)
    return Placement(body.day, body.slot_index, room)


@router.get("/versions")
def list_versions(db: DB, _: CurrentUser, term_id: str | None = None) -> list[dict[str, Any]]:
    query = select(m.TimetableVersion).order_by(m.TimetableVersion.created_at.desc())
    if term_id:
        query = query.where(m.TimetableVersion.term_id == term_id)
    return [versions.summary(v) for v in db.scalars(query)]


@router.post("/versions", status_code=201)
def create_version(body: VersionIn, db: DB, user: Admin) -> dict[str, Any]:
    """An empty draft, to build a timetable by hand."""
    if not db.get(m.Term, body.term_id):
        raise NotFoundError("Semestre introuvable.")
    version = m.TimetableVersion(term_id=body.term_id, name=body.name, created_by=user.email,
                                 profile_id=get_profile(db, None).id)
    db.add(version)
    db.flush()
    versions.refresh_summary(db, version)
    audit.log(db, user, "timetable_version", "CREATE", version.id, after={"name": body.name})
    db.commit()
    return versions.summary(version)


@router.get("/versions/compare")
def compare(a: str, b: str, db: DB, _: CurrentUser) -> dict[str, Any]:
    return versions.compare(db, versions.get_version(db, a), versions.get_version(db, b))


@router.get("/versions/{version_id}")
def read_version(version_id: str, db: DB, _: CurrentUser) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    return versions.summary(version) | {"history": versions.history(db, version_id)}


@router.patch("/versions/{version_id}")
def update_version(version_id: str, body: PatchIn, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    if body.status and version.status == "PUBLISHED" and body.status != "ARCHIVED":
        raise ConflictError("Une version publiée ne peut qu'être archivée. Clonez-la pour la modifier.")
    if body.name:
        version.name = body.name
    if body.status:
        version.status = body.status
    audit.log(db, user, "timetable_version", "UPDATE", version.id, after=body.model_dump(exclude_none=True))
    db.commit()
    return versions.summary(version)


@router.delete("/versions/{version_id}", status_code=204)
def delete_version(version_id: str, db: DB, user: Admin) -> None:
    version = versions.get_version(db, version_id)
    if version.status == "PUBLISHED":
        raise ConflictError("Une version publiée ne peut pas être supprimée.")
    audit.log(db, user, "timetable_version", "DELETE", version.id, before={"name": version.name})
    db.delete(version)
    db.commit()


@router.get("/versions/{version_id}/assignments")
def assignments(version_id: str, db: DB, _: CurrentUser, promotion_id: str | None = None,
                teacher_id: str | None = None, room_id: str | None = None) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    return versions.grid_view(db, version, promotion_id, teacher_id, room_id)


@router.post("/versions/{version_id}/clone", status_code=201)
def clone(version_id: str, body: CloneIn, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.clone(db, versions.get_version(db, version_id), body.name, body.status, user)
    db.commit()
    return versions.summary(version)


@router.post("/versions/{version_id}/publish")
def publish(version_id: str, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    versions.publish(db, version, user)
    db.commit()
    return versions.summary(version)


@router.get("/versions/{version_id}/report")
def report(version_id: str, db: DB, _: CurrentUser) -> dict[str, Any]:
    return versions.score_report(db, versions.get_version(db, version_id))


# --------------------------------------------------------------------------- moves
@router.get("/versions/{version_id}/moves/heatmap")
def heatmap(version_id: str, session_id: str, db: DB, _: CurrentUser) -> list[dict[str, Any]]:
    validator = versions.load_validator(db, versions.get_version(db, version_id))
    if session_id not in validator.problem.sessions:
        raise NotFoundError("Séance introuvable.")
    return [{"day": c.day, "slot_index": c.slot_index, "status": c.status, "delta": c.delta,
             "reasons_fr": list(c.reasons_fr), "best_room_id": c.best_room_id}
            for c in validator.heatmap(session_id)]


@router.post("/versions/{version_id}/moves/validate")
def validate_move(version_id: str, body: MoveIn, db: DB, _: CurrentUser) -> dict[str, Any]:
    validator = versions.load_validator(db, versions.get_version(db, version_id))
    target = _resolve(validator, body)
    result = validator.validate_move(body.session_id, target)
    suggestions = []
    for room_id in validator.ranked_rooms(body.session_id, body.day, body.slot_index)[:5]:
        score = validator.validate_move(body.session_id, Placement(body.day, body.slot_index, room_id)).delta
        suggestions.append({"room_id": room_id, "room": validator.problem.rooms[room_id].name, "score": score})
    rooms = []
    for room_id in validator.problem.room_domain[body.session_id]:
        reason = validator.room_blocker(body.session_id, room_id, body.day, body.slot_index)
        rooms.append({"room_id": room_id, "room": validator.problem.rooms[room_id].name,
                      "capacity": validator.problem.rooms[room_id].capacity, "blocked_fr": reason})
    rooms.sort(key=lambda r: (r["blocked_fr"] is not None, r["room"]))
    return {"hard": [v.as_dict() for v in result.hard], "soft": [v.as_dict() for v in result.soft],
            "delta": result.delta, "status": result.status, "room_id": target.room_id,
            "suggested_rooms": sorted(suggestions, key=lambda s: s["score"]), "rooms": rooms}


def _response(db: DB, version: m.TimetableVersion) -> dict[str, Any]:
    return versions.summary(version) | {"history": versions.history(db, version.id)}


@router.post("/versions/{version_id}/moves/apply")
def apply_move(version_id: str, body: ApplyIn, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    versions.require_editable(version)
    validator = versions.load_validator(db, version)
    sid = body.session_id
    if sid not in validator.problem.sessions:
        raise NotFoundError("Séance introuvable.")
    current = versions.assignments_of(db, version.id).get(sid)
    if current and current.locked:
        raise ConflictError("Cette séance est verrouillée. Déverrouillez-la avant de la déplacer.")
    label = validator.problem.describe(sid)
    if body.day is None or body.slot_index is None:
        state = None
        label = f"Retrait de {label}"
    else:
        target = _resolve(validator, MoveIn(session_id=sid, day=body.day, slot_index=body.slot_index,
                                            room_id=body.room_id))
        result = validator.validate_move(sid, target)
        if result.hard and not body.force:
            raise ConflictError("Ce déplacement crée un conflit dur.", violations=[v.as_dict() for v in result.hard])
        state = {"day": target.day, "slot_index": target.slot, "room_id": target.room_id, "locked": False}
        label = f"Déplacement de {label} au {validator.problem.when_fr(sid, target)}"
    versions.apply_changes(db, version, [(sid, state)], label, user)
    db.commit()
    return _response(db, version)


@router.post("/versions/{version_id}/moves/undo")
def undo(version_id: str, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    label, _ = versions.undo_redo(db, version, redo=False)
    audit.log(db, user, "timetable_version", "UNDO", version.id, after={"label": label})
    db.commit()
    return _response(db, version) | {"label": label}


@router.post("/versions/{version_id}/moves/redo")
def redo(version_id: str, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    label, _ = versions.undo_redo(db, version, redo=True)
    audit.log(db, user, "timetable_version", "REDO", version.id, after={"label": label})
    db.commit()
    return _response(db, version) | {"label": label}


@router.post("/versions/{version_id}/moves/repair")
def propose_repair(version_id: str, body: RepairIn, db: DB, _: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    versions.require_editable(version)
    validator = versions.load_validator(db, version)
    target = _resolve(validator, body)
    problem = get_problem(db, version.term_id)
    result = repair(problem, validator.constraints, validator.state.assignments, body.session_id, target,
                    validator.state.locked, body.radius)

    def place(p: Placement | None) -> dict[str, Any] | None:
        if not p:
            return None
        return {"day": p.day, "slot_index": p.slot, "room_id": p.room_id,
                "room": problem.rooms[p.room_id].name if p.room_id else None}

    return {"ok": result.ok, "message_fr": result.message_fr, "delta": result.delta, "radius": result.radius,
            "diff": [{"session_id": c.session_id, "label": problem.describe(c.session_id), "from": place(c.before),
                      "to": place(c.after)} for c in result.changes]}


@router.post("/versions/{version_id}/moves/repair/accept")
def accept_repair(version_id: str, body: AcceptIn, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    versions.require_editable(version)
    validator = versions.load_validator(db, version)
    before = {v.identity for v in validator.report().violations if v.severity == HARD}
    for change in body.changes:
        _check_target(validator, change.session_id, change.day, change.slot_index, change.room_id)
        locked = validator.state.locked.get(change.session_id)
        if locked:
            raise ConflictError("La réparation déplacerait une séance verrouillée.")
    for change in body.changes:
        validator.apply(change.session_id, Placement(change.day, change.slot_index, change.room_id))
    if any(v.severity == HARD and v.identity not in before for v in validator.report().violations):
        raise ConflictError("La proposition n'est plus valable : la version a changé. Relancez la réparation.")
    changes: list[tuple[str, dict[str, Any] | None]] = [(c.session_id, {"day": c.day, "slot_index": c.slot_index, "room_id": c.room_id, "locked": False})
               for c in body.changes]
    versions.apply_changes(db, version, changes, f"Réparation ({len(changes)} séance(s))", user)
    db.commit()
    return _response(db, version)


@router.post("/versions/{version_id}/assignments/{assignment_id}/lock")
def lock(version_id: str, assignment_id: str, body: LockIn, db: DB, user: Admin) -> dict[str, Any]:
    version = versions.get_version(db, version_id)
    versions.require_editable(version)
    a = db.get(m.Assignment, assignment_id)
    if not a or a.version_id != version_id:
        raise NotFoundError("Affectation introuvable.")
    a.locked = body.locked
    audit.log(db, user, "assignment", "LOCK" if body.locked else "UNLOCK", a.id)
    db.commit()
    return {"id": a.id, "locked": a.locked}
