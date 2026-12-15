"""Reference data endpoints."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.api.v1.crud import crud_router, serialize
from app.core.errors import AppError, NotFoundError
from app.db.base import FSAT_ID
from app.services import audit
from app.services.cache import bump_revision, get_problem
from app.services.expander import audience_label, expand_sessions
from app.services.profiles import constraint_set, get_profile
from app.solver.prechecks import run_prechecks
from app.solver.problem_builder import effective_priority

router = APIRouter()


def _grid_view(db: Session, grid: m.TimeGrid) -> dict[str, Any]:
    return {"slots": [serialize(s) for s in grid.slots]}


def _apply_slots(db: Session, grid: m.TimeGrid, extras: dict[str, Any]) -> None:
    slots = extras.get("slots")
    if slots is None:
        return
    ordered = sorted(slots, key=lambda s: s["start_minute"])
    if any(a["end_minute"] > b["start_minute"] for a, b in zip(ordered, ordered[1:], strict=False)) or any(
            s["start_minute"] >= s["end_minute"] for s in ordered):
        raise AppError("Les créneaux d'une grille doivent être valides et ne pas se chevaucher.")
    current = {s.index: s for s in grid.slots}
    result = []
    for data in slots:
        slot = current.get(data["index"]) or m.TimeSlot(index=data["index"])
        for key in ("start_minute", "end_minute", "half_day", "is_midday", "label"):
            setattr(slot, key, data[key])
        result.append(slot)
    grid.slots = result


def _term_view(db: Session, term: m.Term) -> dict[str, Any]:
    parity = "impairs" if term.parity == "ODD" else "pairs"
    return {"label": f"{term.academic_year.code} — semestres {parity}", "year": term.academic_year.code}


def _teacher_view(db: Session, t: m.Teacher) -> dict[str, Any]:
    return {"display_name": t.display_name, "effective_priority": effective_priority(t)}


def _room_view(db: Session, r: m.Room) -> dict[str, Any]:
    return {"type_code": r.room_type.code}


def _promotion_view(db: Session, p: m.Promotion) -> dict[str, Any]:
    return {"program_code": p.program.code if p.program else None,
            "group_count": sum(not g.is_whole_promotion for g in p.groups)}


def _module_view(db: Session, x: m.Module) -> dict[str, Any]:
    return {"promotion_code": x.promotion.code}


def _requirement_view(db: Session, r: m.SessionRequirement) -> dict[str, Any]:
    return {
        "module_code": r.module.code, "module_name": r.module.name,
        "promotion_id": r.module.promotion_id, "promotion_code": r.module.promotion.code,
        "audience_ids": [g.id for g in r.audience], "audience_label": audience_label(r),
        "teacher_ids": [t.teacher_id for t in r.teachers],
        "teachers": [t.teacher.display_name for t in r.teachers],
        "room_type_ids": [t.id for t in r.room_types], "room_types": [t.code for t in r.room_types],
    }


def _apply_requirement(db: Session, req: m.SessionRequirement, extras: dict[str, Any]) -> None:
    db.flush() if req in db and req.id else None
    if extras.get("audience_ids") is not None:
        module = db.get(m.Module, req.module_id)
        groups = list(db.scalars(select(m.StudentGroup).where(m.StudentGroup.id.in_(extras["audience_ids"]))))
        if not groups or not module or any(g.promotion_id != module.promotion_id for g in groups):
            raise AppError("L'audience doit être composée de groupes de la promotion du module.")
        req.audience = groups
    if extras.get("room_type_ids") is not None:
        req.room_types = list(db.scalars(select(m.RoomType).where(m.RoomType.id.in_(extras["room_type_ids"]))))
    if extras.get("teacher_ids") is not None:
        current = {t.teacher_id: t for t in req.teachers}
        req.teachers = [current.get(tid) or m.RequirementTeacher(teacher_id=tid, role="MAIN" if i == 0 else "CO")
                        for i, tid in enumerate(dict.fromkeys(extras["teacher_ids"]))]
    if not req.audience:
        raise AppError("Choisissez l'audience (au moins un groupe).")
    if req.sessions_per_week is not None and not 1 <= req.sessions_per_week <= 12:
        raise AppError("Le nombre de séances par semaine doit être entre 1 et 12.")


ID_LIST = list[str] | None

router.include_router(crud_router("establishments", m.Establishment))
router.include_router(crud_router("academic-years", m.AcademicYear))
router.include_router(crud_router("terms", m.Term, view=_term_view, order=("parity",)))
router.include_router(crud_router("time-grids", m.TimeGrid, extra={"slots": list[dict[str, Any]] | None},
                                  view=_grid_view, apply=_apply_slots))
router.include_router(crud_router("working-days", m.WorkingDay, order=("day",)))
router.include_router(crud_router("departments", m.Department))
router.include_router(crud_router("programs", m.Program))
router.include_router(crud_router("promotions", m.Promotion, view=_promotion_view))
router.include_router(crud_router("student-groups", m.StudentGroup, order=("promotion_id", "code")))
router.include_router(crud_router("pathway-links", m.PathwayLink, order=("from_promotion_id",)))
router.include_router(crud_router("teachers", m.Teacher, view=_teacher_view, order=("last_name",)))
router.include_router(crud_router("teacher-unavailabilities", m.TeacherUnavailability, order=("teacher_id", "day")))
router.include_router(crud_router("teacher-preferences", m.TeacherPreference, order=("teacher_id",)))
router.include_router(crud_router("room-types", m.RoomType))
router.include_router(crud_router("rooms", m.Room, view=_room_view))
router.include_router(crud_router("room-availabilities", m.RoomAvailability, order=("room_id", "day")))
router.include_router(crud_router("external-reservations", m.ExternalReservation,
                                  order=("day", "start_minute", "room_id")))
router.include_router(crud_router("modules", m.Module, view=_module_view, order=("promotion_id", "code")))
router.include_router(crud_router(
    "session-requirements", m.SessionRequirement,
    extra={"audience_ids": ID_LIST, "teacher_ids": ID_LIST, "room_type_ids": ID_LIST},
    view=_requirement_view, apply=_apply_requirement, order=("module_id", "kind")))


@router.get("/promotions/{promotion_id}/groups", tags=["promotions"])
def promotion_groups(promotion_id: str, db: DB, _: CurrentUser) -> list[dict[str, Any]]:
    query = select(m.StudentGroup).where(m.StudentGroup.promotion_id == promotion_id).order_by(m.StudentGroup.code)
    return [serialize(g) for g in db.scalars(query)]


@router.post("/session-requirements/expand", tags=["session-requirements"])
def expand(term_id: str, db: DB, user: Admin) -> dict[str, int]:
    count = expand_sessions(db, term_id)
    audit.log(db, user, "session", "EXPAND", term_id, after={"sessions": count})
    bump_revision(db)
    db.commit()
    return {"sessions": count}


@router.get("/terms/{term_id}/precheck", tags=["terms"])
def precheck(term_id: str, db: DB, _: CurrentUser, profile_id: str | None = None) -> list[dict[str, Any]]:
    if not db.get(m.Term, term_id):
        raise NotFoundError("Semestre introuvable.")
    problem = get_problem(db, term_id)
    return [f.as_dict() for f in run_prechecks(problem, constraint_set(get_profile(db, profile_id)))]


class EstablishmentSettings(BaseModel):
    name: str
    header_lines: list[str]


@router.put("/settings/establishment", tags=["establishments"])
def save_establishment(body: EstablishmentSettings, db: DB, user: Admin) -> dict[str, Any]:
    establishment = db.get(m.Establishment, FSAT_ID)
    assert establishment
    establishment.name, establishment.header_lines = body.name, body.header_lines
    audit.log(db, user, "establishment", "UPDATE", FSAT_ID, after=body.model_dump())
    db.commit()
    return serialize(establishment)
