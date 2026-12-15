"""Database -> immutable ``Problem``."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.domain.problem import (
    GroupInfo,
    Preference,
    Problem,
    PromotionInfo,
    RoomInfo,
    SessionInfo,
    TeacherInfo,
    Window,
)
from app.domain.time_grid import DAYS, Grid, Slot
from app.services.expander import term_requirements


def effective_priority(teacher: m.Teacher) -> int:
    """S06: explicit priority, else derived from seniority."""
    if teacher.priority:
        return teacher.priority
    return min(5, 1 + (teacher.seniority_years or 0) // 5)


def load_grids(db: Session) -> dict[str, tuple[str, Grid]]:
    return {
        g.id: (g.code, Grid(g.code, tuple(Slot(s.index, s.start_minute, s.end_minute, s.half_day, s.is_midday)
                                          for s in g.slots)))
        for g in db.scalars(select(m.TimeGrid))
    }


def build_problem(db: Session, term_id: str, promotion_ids: list[str] | None = None) -> Problem:
    grids_by_id = load_grids(db)
    query = select(m.Promotion).where(m.Promotion.term_id == term_id)
    promos = {p.id: p for p in db.scalars(query)}
    selected = set(promotion_ids or promos)

    promotions = {
        p.id: PromotionInfo(p.id, p.code, p.name, p.semester_number, p.headcount, grids_by_id[p.time_grid_id][0],
                            p.max_slots_per_day, p.program.color_hex if p.program else "#64748B")
        for p in promos.values()
    }

    all_groups = list(db.scalars(select(m.StudentGroup).where(m.StudentGroup.promotion_id.in_(list(promos)))))
    subgroups: dict[str, list[m.StudentGroup]] = defaultdict(list)
    for g in all_groups:
        if not g.is_whole_promotion:
            subgroups[g.promotion_id].append(g)
    # Atomic groups: the subgroups, or the implicit whole-promotion group when there are none.
    atomic = {pid: subgroups.get(pid) or [g for g in all_groups if g.promotion_id == pid and g.is_whole_promotion]
              for pid in promos}
    groups = {
        g.id: GroupInfo(g.id, promos[pid].code if g.is_whole_promotion else g.code, pid, g.headcount)
        for pid, members in atomic.items()
        for g in members
    }

    reservations: dict[str, list[Window]] = defaultdict(list)
    for x in db.scalars(select(m.ExternalReservation).where(m.ExternalReservation.term_id == term_id)):
        reservations[x.room_id].append(Window(x.day, x.start_minute, x.end_minute, x.owner_label))
    closed: dict[str, list[Window]] = defaultdict(list)
    opened: dict[str, list[Window]] = defaultdict(list)
    for a in db.scalars(select(m.RoomAvailability)):
        (opened if a.kind == "OPEN" else closed)[a.room_id].append(Window(a.day, a.start_minute, a.end_minute))
    rooms = {
        r.id: RoomInfo(r.id, r.code, r.name, r.room_type.code, r.capacity, r.capacity_estimated,
                       frozenset(e.split(":")[0] for e in r.equipment), r.active, r.room_type.is_bookable,
                       tuple(closed[r.id]), tuple(opened[r.id]), tuple(reservations[r.id]), r.is_exam_room)
        for r in db.scalars(select(m.Room).order_by(m.Room.code))
    }

    unavailable: dict[str, list[Window]] = defaultdict(list)
    for u in db.scalars(select(m.TeacherUnavailability)):
        unavailable[u.teacher_id].append(Window(u.day, u.start_minute, u.end_minute, u.reason or ""))
    preferences: dict[str, list[Preference]] = defaultdict(list)
    for p in db.scalars(select(m.TeacherPreference)):
        preferences[p.teacher_id].append(Preference(p.kind, p.day, p.slot_index, p.weight_override, p.strict))
    teachers = {
        t.id: TeacherInfo(t.id, t.code, t.display_name, effective_priority(t), tuple(unavailable[t.id]),
                          tuple(preferences[t.id]))
        for t in db.scalars(select(m.Teacher))
    }

    sessions_by_owner: dict[str, list[m.Session]] = defaultdict(list)
    for s in db.scalars(select(m.Session).where(m.Session.term_id == term_id).order_by(m.Session.occurrence_index)):
        sessions_by_owner[s.requirement_id].append(s)

    sessions: dict[str, SessionInfo] = {}
    for members in term_requirements(db, term_id):
        owner = members[0]
        member_promos = tuple(dict.fromkeys(r.module.promotion_id for r in members))
        if not selected.intersection(member_promos):
            continue
        audience: set[str] = set()
        for r in members:
            pid = r.module.promotion_id
            if any(g.is_whole_promotion for g in r.audience):
                audience.update(g.id for g in atomic[pid])
            else:
                audience.update(g.id for g in r.audience)
        types = [frozenset(t.code for t in r.room_types) for r in members]
        common = frozenset.intersection(*types) if types else frozenset()
        label = "/".join(promos[p].code for p in member_promos)
        if len(members) == 1 and not any(g.is_whole_promotion for g in owner.audience):
            label += " " + "+".join(sorted(g.code for g in owner.audience))
        for s in sessions_by_owner.get(owner.id, []):
            sessions[s.id] = SessionInfo(
                id=s.id,
                module_id=owner.module_id,
                module_code=owner.module.code,
                module_name=owner.module.name,
                kind=owner.kind,
                duration=owner.duration_slots,
                grid_code=promotions[owner.module.promotion_id].grid_code,
                audience=frozenset(audience),
                audience_label=label,
                promotion_ids=member_promos,
                teacher_ids=tuple(dict.fromkeys(t.teacher_id for r in members for t in r.teachers)),
                headcount=s.computed_headcount,
                headcount_estimated=any(promos[p].headcount_estimated for p in member_promos),
                room_types=common or frozenset.union(*types),
                equipment=frozenset(e for r in members for e in r.required_equipment),
                fixed_room_id=owner.fixed_room_id,
                preferred_room_id=owner.preferred_room_id,
                repeater_promotions=frozenset(r.module.promotion_id for r in members if r.module.has_repeaters),
                start_week=owner.start_week,
                requirement_id=owner.id,
                module_ids=tuple(dict.fromkeys(r.module_id for r in members)),
                is_rotation=owner.is_rotation,
            )

    links = tuple(
        (x.from_promotion_id, x.to_promotion_id)
        for x in db.scalars(select(m.PathwayLink))
        if x.from_promotion_id in promos and x.to_promotion_id in promos
    )
    working = {w.day: w for w in db.scalars(select(m.WorkingDay))}
    days = tuple(d for d in DAYS if d not in working or working[d].enabled)
    return Problem(
        grids=dict(grids_by_id.values()),
        promotions=promotions,
        groups=groups,
        rooms=rooms,
        teachers=teachers,
        sessions=sessions,
        links=links,
        days=days,
        days_without_afternoon=frozenset(d for d, w in working.items() if not w.afternoon_enabled),
    )
