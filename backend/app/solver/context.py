"""CP-SAT model contexts handed to ``BaseConstraint.post`` / ``post_rooms``."""

from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from functools import cached_property
from typing import Any

from ortools.sat.python import cp_model

from app.domain.constraints.registry import ConstraintSet
from app.domain.problem import Placement, Problem

Lit = Any  # cp_model literal
Expr = Any  # cp_model linear expression or int


class _Objective:
    def __init__(self, model: cp_model.CpModel) -> None:
        self.model = model
        self.penalties: list[tuple[str, int, Expr]] = []

    def penalize(self, code: str, expr: Expr, weight: int) -> None:
        if weight and not (isinstance(expr, int) and expr == 0):
            self.penalties.append((code, weight, expr))

    def excess(self, expr: Expr, limit: int, upper: int) -> Expr:
        """Variable >= max(0, expr - limit); tight because it is minimised."""
        if upper <= limit:
            return 0
        var = self.model.new_int_var(0, upper - limit, "")
        self.model.add(var >= expr - limit)
        return var

    def both(self, a: Lit, b: Lit) -> Lit:
        """Literal forced true when a and b are true (for penalties)."""
        var = self.model.new_bool_var("")
        self.model.add_bool_or([a.Not(), b.Not(), var])
        return var

    def minimise(self) -> None:
        if self.penalties:
            self.model.minimize(sum(w * e for _, w, e in self.penalties))


class ModelContext(_Objective):
    """Time phase: one boolean per (session, day, start slot)."""

    def __init__(
        self,
        problem: Problem,
        constraints: ConstraintSet,
        locked: Mapping[str, Placement] | None = None,
        reference: Mapping[str, Placement] | None = None,
        diagnose: bool = False,
    ) -> None:
        super().__init__(cp_model.CpModel())
        self.problem = problem
        self.constraints = constraints
        self.locked = dict(locked or {})
        self.reference = dict(reference or {})
        self.diagnose = diagnose
        self.assumptions: dict[Hashable, Lit] = {}
        self.starts: dict[str, dict[tuple[str, int], Lit]] = {}
        self.present: dict[str, Lit] = {}
        self._cover: dict[tuple[str, str, int, int], list[Lit]] = defaultdict(list)
        self._or: dict[frozenset[int], Lit] = {}
        self._create_variables()

    def _create_variables(self) -> None:
        for sid, s in self.problem.sessions.items():
            variables = {}
            for day, slot in self.problem.all_starts(sid):
                var = self.model.new_bool_var(f"x_{sid}_{day}_{slot}")
                variables[(day, slot)] = var
                start, end = self.problem.grids[s.grid_code].interval(slot, s.duration)
                for a, b in self.problem.segments[day]:
                    if start <= a and b <= end:
                        self._cover[(sid, day, a, b)].append(var)
            self.starts[sid] = variables

    # ----- expressions -----
    def covering(self, sid: str, day: str, segment: tuple[int, int]) -> list[Lit]:
        return self._cover.get((sid, day, *segment), [])

    def slot_starts(self, sid: str, day: str, grid_code: str, slot_index: int) -> list[Lit]:
        """Start variables of ``sid`` whose interval overlaps a slot of ``grid_code``."""
        slot = self.problem.grids[grid_code].slot(slot_index)
        grid = self.problem.grid_of(sid)
        duration = self.problem.sessions[sid].duration
        out = []
        for (d, k), var in self.starts[sid].items():
            if d != day or slot is None:
                continue
            start, end = grid.interval(k, duration)
            if start < slot.end and slot.start < end:
                out.append(var)
        return out

    def any_of(self, literals: list[Lit]) -> Expr:
        """0, the single literal, or a variable equal to OR(literals)."""
        if not literals:
            return 0
        if len(literals) == 1:
            return literals[0]
        key = frozenset(v.index for v in literals)
        if key not in self._or:
            var = self.model.new_bool_var("")
            self.model.add_max_equality(var, literals)
            self._or[key] = var
        return self._or[key]

    def cohort_grid(self, cohort_id: str) -> str:
        cohort = self.problem.cohorts[cohort_id]
        return self.problem.promotions[cohort.promotion_id].grid_code

    def cohort_busy(self, cohort_id: str, day: str, slot_index: int) -> Expr:
        grid = self.cohort_grid(cohort_id)
        literals: list[Lit] = []
        for sid in self.problem.cohorts[cohort_id].session_ids:
            literals.extend(self.slot_starts(sid, day, grid, slot_index))
        return self.any_of(literals)

    def promotion_busy(self, promotion_id: str, session_ids: Iterable[str], day: str, slot_index: int) -> Expr:
        grid = self.problem.promotions[promotion_id].grid_code
        literals: list[Lit] = []
        for sid in session_ids:
            literals.extend(self.slot_starts(sid, day, grid, slot_index))
        return self.any_of(literals)

    @cached_property
    def teacher_grid(self) -> dict[str, str]:
        result = {}
        for tid, sids in self.problem.sessions_of_teacher.items():
            codes = [self.problem.sessions[s].grid_code for s in sids]
            result[tid] = max(sorted(set(codes)), key=codes.count)
        return result

    def teacher_busy(self, teacher_id: str, day: str, slot_index: int) -> Expr:
        grid = self.teacher_grid[teacher_id]
        literals: list[Lit] = []
        for sid in self.problem.sessions_of_teacher[teacher_id]:
            literals.extend(self.slot_starts(sid, day, grid, slot_index))
        return self.any_of(literals)

    # ----- hard constraints (guarded by assumptions in diagnosis mode) -----
    def enforce(self, constraint: Any, key: Hashable) -> None:
        if not self.diagnose:
            return
        literal = self.assumptions.get(key)
        if literal is None:
            literal = self.assumptions[key] = self.model.new_bool_var(f"assume_{len(self.assumptions)}")
        constraint.only_enforce_if(literal)

    def forbid(self, sid: str, day: str, slot: int, key: Hashable) -> None:
        var = self.starts[sid].get((day, slot))
        if var is not None:
            self.enforce(self.model.add(var == 0), key)


class RoomContext(_Objective):
    """Room phase: times are fixed, one boolean per (session, candidate room)."""

    def __init__(
        self,
        problem: Problem,
        times: Mapping[str, Placement],
        candidates: Mapping[str, list[str]],
        reference: Mapping[str, Placement] | None = None,
    ) -> None:
        super().__init__(cp_model.CpModel())
        self.problem = problem
        self.times = dict(times)
        self.reference = dict(reference or {})
        self.y: dict[str, dict[str, Lit]] = {
            sid: {rid: self.model.new_bool_var(f"y_{sid}_{rid}") for rid in rooms}
            for sid, rooms in candidates.items()
        }
