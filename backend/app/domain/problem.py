"""Immutable description of a timetabling instance, shared by the validator and the solver."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property

from app.domain.time_grid import DAY_FR, DAYS, Grid, fmt_time, overlaps


@dataclass(frozen=True)
class Window:
    """A blocked (or open) weekly interval."""

    day: str
    start: int
    end: int
    label: str = ""

    def hits(self, day: str, start: int, end: int) -> bool:
        return self.day == day and overlaps(self.start, self.end, start, end)


@dataclass(frozen=True)
class Preference:
    kind: str  # PREFERRED_DAY | AVOID_DAY | PREFERRED_SLOT | AVOID_SLOT
    day: str | None = None
    slot_index: int | None = None
    weight_override: int | None = None
    strict: bool = False


@dataclass(frozen=True)
class RoomInfo:
    id: str
    code: str
    name: str
    type_code: str
    capacity: int
    capacity_estimated: bool = False
    equipment: frozenset[str] = frozenset()
    active: bool = True
    bookable: bool = True
    closed: tuple[Window, ...] = ()
    open: tuple[Window, ...] = ()
    external: tuple[Window, ...] = ()
    is_exam_room: bool = False

    def closed_reason(self, day: str, start: int, end: int) -> str | None:
        """H05: why the room is shut on this interval, or None."""
        if any(w.hits(day, start, end) for w in self.closed):
            return "fermée"
        openings = [w for w in self.open if w.day == day]
        if self.open and not any(w.start <= start and end <= w.end for w in openings):
            return "hors des plages d'ouverture"
        return None

    def external_owner(self, day: str, start: int, end: int) -> Window | None:
        return next((w for w in self.external if w.hits(day, start, end)), None)

    def available(self, day: str, start: int, end: int) -> bool:
        return self.closed_reason(day, start, end) is None and self.external_owner(day, start, end) is None


@dataclass(frozen=True)
class TeacherInfo:
    id: str
    code: str
    name: str
    priority: int = 1
    unavailable: tuple[Window, ...] = ()
    preferences: tuple[Preference, ...] = ()


@dataclass(frozen=True)
class GroupInfo:
    id: str
    code: str
    promotion_id: str
    headcount: int | None = None


@dataclass(frozen=True)
class PromotionInfo:
    id: str
    code: str
    name: str
    semester: int
    headcount: int
    grid_code: str
    max_slots_per_day: int | None = None
    color: str = "#64748B"


@dataclass(frozen=True)
class SessionInfo:
    id: str
    module_id: str
    module_code: str
    module_name: str
    kind: str
    duration: int
    grid_code: str
    audience: frozenset[str]  # atomic group ids
    audience_label: str
    promotion_ids: tuple[str, ...]
    teacher_ids: tuple[str, ...]
    headcount: int
    headcount_estimated: bool = False
    room_types: frozenset[str] = frozenset()
    equipment: frozenset[str] = frozenset()
    fixed_room_id: str | None = None
    preferred_room_id: str | None = None
    repeater_promotions: frozenset[str] = frozenset()
    start_week: int = 1
    requirement_id: str = ""
    module_ids: tuple[str, ...] = ()
    is_rotation: bool = False

    @property
    def label(self) -> str:
        return f"{self.kind.replace('_', '/')} {self.module_name}"


@dataclass(frozen=True)
class Placement:
    day: str
    slot: int
    room_id: str | None = None


@dataclass(frozen=True)
class Cohort:
    """Atomic groups that attend exactly the same sessions: students with one timetable."""

    id: str
    label: str
    promotion_id: str
    group_ids: tuple[str, ...]
    session_ids: tuple[str, ...]


@dataclass(frozen=True)
class Problem:
    grids: Mapping[str, Grid]
    promotions: Mapping[str, PromotionInfo]
    groups: Mapping[str, GroupInfo]
    rooms: Mapping[str, RoomInfo]
    teachers: Mapping[str, TeacherInfo]
    sessions: Mapping[str, SessionInfo]
    links: tuple[tuple[str, str], ...] = ()
    days: tuple[str, ...] = DAYS
    days_without_afternoon: frozenset[str] = field(default_factory=frozenset)

    # ----- derived indexes -----
    @cached_property
    def cohorts(self) -> Mapping[str, Cohort]:
        attended: dict[str, list[str]] = defaultdict(list)
        for sid in sorted(self.sessions):
            for gid in self.sessions[sid].audience:
                attended[gid].append(sid)
        classes: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
        for gid, sids in attended.items():
            classes[(self.groups[gid].promotion_id, tuple(sids))].append(gid)
        result: dict[str, Cohort] = {}
        for (promotion_id, attended_ids), gids in sorted(classes.items(), key=lambda kv: min(self.groups[g].code for g in kv[1])):
            gids.sort(key=lambda g: self.groups[g].code)
            promo = self.promotions[promotion_id]
            all_groups = [g for g in self.groups.values() if g.promotion_id == promotion_id]
            label = promo.code if len(gids) == len(all_groups) else f"{promo.code}-{'+'.join(self.groups[g].code for g in gids)}"
            result[gids[0]] = Cohort(gids[0], label, promotion_id, tuple(gids), attended_ids)
        return result

    @cached_property
    def cohorts_of(self) -> Mapping[str, tuple[str, ...]]:
        index: dict[str, list[str]] = defaultdict(list)
        for cid, cohort in self.cohorts.items():
            for sid in cohort.session_ids:
                index[sid].append(cid)
        return {sid: tuple(index[sid]) for sid in self.sessions}

    @cached_property
    def sessions_of_teacher(self) -> Mapping[str, tuple[str, ...]]:
        index: dict[str, list[str]] = defaultdict(list)
        for sid in sorted(self.sessions):
            for tid in self.sessions[sid].teacher_ids:
                index[tid].append(sid)
        return {tid: tuple(v) for tid, v in index.items()}

    @cached_property
    def sessions_of_module(self) -> Mapping[str, tuple[str, ...]]:
        index: dict[str, list[str]] = defaultdict(list)
        for sid in sorted(self.sessions):
            for mid in self.sessions[sid].module_ids or (self.sessions[sid].module_id,):
                index[mid].append(sid)
        return {mid: tuple(v) for mid, v in index.items()}

    @cached_property
    def sessions_of_promotion(self) -> Mapping[str, tuple[str, ...]]:
        index: dict[str, list[str]] = defaultdict(list)
        for sid in sorted(self.sessions):
            for pid in self.sessions[sid].promotion_ids:
                index[pid].append(sid)
        return {pid: tuple(v) for pid, v in index.items()}

    @cached_property
    def room_domain(self) -> Mapping[str, tuple[str, ...]]:
        """H06: rooms compatible with each session."""
        return {
            sid: tuple(rid for rid, room in self.rooms.items() if self.room_incompatibility(s, room) is None)
            for sid, s in self.sessions.items()
        }

    @cached_property
    def segments(self) -> Mapping[str, tuple[tuple[int, int], ...]]:
        """Elementary intervals of a day, cut at every slot boundary of every grid."""
        points = sorted({p for g in self.grids.values() for s in g.slots for p in (s.start, s.end)})
        pieces = [(a, b) for a, b in zip(points, points[1:], strict=False)
                  if any(s.start <= a and b <= s.end for g in self.grids.values() for s in g.slots)]
        return {day: tuple(pieces) for day in self.days}

    # ----- helpers -----
    def room_incompatibility(self, s: SessionInfo, room: RoomInfo) -> str | None:
        if not room.active or not room.bookable:
            return "salle non réservable"
        if s.fixed_room_id:
            return None if room.id == s.fixed_room_id else "une autre salle est imposée"
        if s.room_types and room.type_code not in s.room_types:
            return "type de salle non accepté"
        if not s.equipment <= room.equipment:
            return "équipement manquant : " + ", ".join(sorted(s.equipment - room.equipment))
        # Capacity is only enforced when both figures come from real data (not import defaults).
        if not room.capacity_estimated and not s.headcount_estimated and room.capacity < s.headcount:
            return f"capacité insuffisante ({room.capacity} places pour {s.headcount} étudiants)"
        return None

    def grid_of(self, sid: str) -> Grid:
        return self.grids[self.sessions[sid].grid_code]

    def interval(self, sid: str, placement: Placement) -> tuple[int, int]:
        return self.grid_of(sid).interval(placement.slot, self.sessions[sid].duration)

    def when_fr(self, sid: str, placement: Placement) -> str:
        start, end = self.interval(sid, placement)
        return f"{DAY_FR[placement.day]} {fmt_time(start)}–{fmt_time(end)}"

    def all_starts(self, sid: str) -> list[tuple[str, int]]:
        """Every (day, slot) of the session's grid where it fits without overflowing."""
        s = self.sessions[sid]
        grid = self.grids[s.grid_code]
        return [(d, slot.index) for d in self.days for slot in grid.slots
                if len(grid.span(slot.index, s.duration)) == s.duration]

    def describe(self, sid: str) -> str:
        s = self.sessions[sid]
        return f"{s.label} ({s.audience_label})"
