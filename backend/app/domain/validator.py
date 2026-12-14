"""Incremental validator: full report, move validation and heatmap."""

from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field

from app.domain.constraints.base import HARD, BaseConstraint, Violation
from app.domain.constraints.registry import ConstraintSet
from app.domain.problem import Placement, Problem
from app.domain.state import State
from app.domain.time_grid import fmt_time, overlaps


@dataclass(frozen=True)
class MoveResult:
    hard: tuple[Violation, ...]
    soft: tuple[Violation, ...]
    delta: int
    room_id: str | None

    @property
    def status(self) -> str:
        if self.hard:
            return "HARD"
        return "DEGRADE" if self.delta > 0 else "OK"


@dataclass(frozen=True)
class Cell:
    day: str
    slot_index: int
    status: str  # OK | DEGRADE | HARD | OUT
    delta: int = 0
    reasons_fr: tuple[str, ...] = field(default=())
    best_room_id: str | None = None


@dataclass(frozen=True)
class Report:
    violations: tuple[Violation, ...]

    @property
    def hard_count(self) -> int:
        return sum(v.severity == HARD for v in self.violations)

    @property
    def soft_penalty(self) -> int:
        return sum(v.penalty for v in self.violations)

    def by_constraint(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for v in self.violations:
            row = out.setdefault(v.code, {"count": 0, "penalty": 0, "hard": 0})
            row["count"] += 1
            row["penalty"] += v.penalty
            row["hard"] += v.severity == HARD
        return out


class IncrementalValidator:
    def __init__(
        self,
        problem: Problem,
        constraints: ConstraintSet | None = None,
        assignments: dict[str, Placement] | None = None,
        locked: dict[str, Placement] | None = None,
        reference: dict[str, Placement] | None = None,
    ) -> None:
        self.problem = problem
        self.constraints = constraints or ConstraintSet()
        self.state = State(problem, assignments, locked, reference)

    # ----- reports -----
    def report(self) -> Report:
        violations: list[Violation] = []
        for constraint in self.constraints:
            violations.extend(self._evaluate(constraint, constraint.all_keys(self.state)))
        return Report(tuple(violations))

    def violations_of(self, sid: str) -> list[Violation]:
        return [v for c in self.constraints for v in c.check(self.state, sid)]

    def _evaluate(self, constraint: BaseConstraint, keys: Iterable[Hashable]) -> list[Violation]:
        seen: dict[Hashable, Violation] = {}
        for key in keys:
            for v in constraint.evaluate(self.state, key):
                # A pair of sessions sharing two groups or teachers is one clash, not two.
                identity = (v.sessions, v.message_fr) if constraint.code != "H03" else tuple(sorted(v.sessions))
                seen.setdefault(identity, v)
        return list(seen.values())

    # ----- moves -----
    def apply(self, sid: str, placement: Placement | None) -> Placement | None:
        return self.state.place(sid, placement)

    def validate_move(self, sid: str, placement: Placement) -> MoveResult:
        """Effect of moving one session, without applying it."""
        previous = self.state.assignments.get(sid)
        affected: list[tuple[BaseConstraint, list[Hashable]]] = []
        for c in self.constraints:
            keys = dict.fromkeys([*c.keys_for(self.state, sid, previous), *c.keys_for(self.state, sid, placement)])
            affected.append((c, list(keys)))
        before = sum(v.penalty for c, keys in affected for v in self._evaluate(c, keys))
        self.state.place(sid, placement)
        try:
            after = [v for c, keys in affected for v in self._evaluate(c, keys)]
        finally:
            self.state.place(sid, previous)
        mine = [v for v in after if sid in v.sessions]
        return MoveResult(
            tuple(v for v in mine if v.severity == HARD),
            tuple(v for v in mine if v.severity != HARD),
            sum(v.penalty for v in after) - before,
            placement.room_id,
        )

    # ----- rooms -----
    def room_blocker(self, sid: str, room_id: str, day: str, slot: int) -> str | None:
        """Why the room cannot take the session there (compatibility or occupation), else None."""
        room = self.problem.rooms[room_id]
        s = self.problem.sessions[sid]
        reason = self.problem.room_incompatibility(s, room)
        if reason:
            return reason
        start, end = self.problem.grid_of(sid).interval(slot, s.duration)
        closed = room.closed_reason(day, start, end)
        if closed:
            return closed
        owner = room.external_owner(day, start, end)
        if owner:
            return f"réservée {owner.label}"
        for other in sorted(self.state.by_room.get((room_id, day), ())):
            if other != sid and overlaps(start, end, *self.state.interval(other)):
                return f"occupée par {self.problem.describe(other)}"
        return None

    def ranked_rooms(self, sid: str, day: str, slot: int) -> list[str]:
        """Free compatible rooms, best first: current, preferred, then tightest capacity."""
        s = self.problem.sessions[sid]
        current = self.state.assignments.get(sid)
        free = [r for r in self.problem.room_domain[sid] if self.room_blocker(sid, r, day, slot) is None]

        def key(room_id: str) -> tuple[bool, bool, int, int, str]:
            room = self.problem.rooms[room_id]
            type_penalty = 0 if room.type_code != "AMPHI" or s.headcount > 60 else 1
            return (
                not (current and current.room_id == room_id),
                s.preferred_room_id != room_id,
                type_penalty,
                abs(room.capacity - s.headcount),
                room.code,
            )

        return sorted(free, key=key)

    def best_room(self, sid: str, day: str, slot: int) -> str | None:
        ranked = self.ranked_rooms(sid, day, slot)
        if ranked:
            return ranked[0]
        current = self.state.assignments.get(sid)
        if current and current.room_id:
            return current.room_id
        domain = self.problem.room_domain[sid]
        return domain[0] if domain else None

    # ----- heatmap -----
    def heatmap(self, sid: str) -> list[Cell]:
        s = self.problem.sessions[sid]
        grid = self.problem.grid_of(sid)
        cells: list[Cell] = []
        for day in self.problem.days:
            for slot in grid.slots:
                covered = grid.span(slot.index, s.duration)
                if len(covered) != s.duration or not grid.is_contiguous(slot.index, s.duration):
                    cells.append(Cell(day, slot.index, "OUT", reasons_fr=("La séance ne tient pas ici.",)))
                    continue
                room = self.best_room(sid, day, slot.index)
                result = self.validate_move(sid, Placement(day, slot.index, room))
                out_of_domain = [v for v in result.hard if v.code in ("H07", "H10", "H11")]
                status = "OUT" if out_of_domain else result.status
                reasons = [v.message_fr for v in (result.hard or result.soft)]
                if status == "OK" and not reasons:
                    reasons = [f"Libre ({fmt_time(slot.start)})."]
                cells.append(Cell(day, slot.index, status, result.delta, tuple(reasons[:4]), room))
        return cells
