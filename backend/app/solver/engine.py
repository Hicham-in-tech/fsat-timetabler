"""Solver pipeline: phase A (times) → phase B (rooms) → phase C (large neighbourhood search)."""

import random
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from app.domain.constraints.registry import ConstraintSet
from app.domain.problem import Placement, Problem
from app.domain.validator import IncrementalValidator, Report
from app.solver.context import ModelContext, RoomContext

MISSING_ROOM_PENALTY = 1_000_000
ProgressFn = Callable[[dict[str, Any]], None]


@dataclass
class SolverOptions:
    time_limit_seconds: float = 90
    num_workers: int = 8
    random_seed: int = 42
    optimality_gap: float = 0.01
    lns_rounds: int = 200


@dataclass
class SolveResult:
    status: str  # SUCCEEDED | INFEASIBLE | FAILED | CANCELLED
    assignments: dict[str, Placement] = field(default_factory=dict)
    report: Report | None = None
    phase_a_score: int = 0
    elapsed: float = 0.0
    bound: float = 0.0
    lns_improvements: int = 0
    message: str = ""


def score(report: Report) -> int:
    return report.soft_penalty + MISSING_ROOM_PENALTY * report.hard_count


class _Progress(cp_model.CpSolverSolutionCallback):
    def __init__(self, emit: ProgressFn, phase: str, started: float) -> None:
        super().__init__()
        self.emit, self.phase, self.started = emit, phase, started
        self.count, self.last = 0, 0.0

    def on_solution_callback(self) -> None:
        self.count += 1
        now = time.monotonic()
        if now - self.last >= 0.5:
            self.last = now
            self.emit({"phase": self.phase, "objective": self.objective_value, "bound": self.best_objective_bound,
                       "elapsed": round(now - self.started, 2), "solutions": self.count})


class Engine:
    def __init__(
        self,
        problem: Problem,
        constraints: ConstraintSet,
        options: SolverOptions | None = None,
        locked: Mapping[str, Placement] | None = None,
        reference: Mapping[str, Placement] | None = None,
        progress: ProgressFn | None = None,
        stop: threading.Event | None = None,
    ) -> None:
        self.problem = problem
        self.constraints = constraints
        self.options = options or SolverOptions()
        self.locked = dict(locked or {})
        self.reference = dict(reference or {})
        self.emit: ProgressFn = progress or (lambda _: None)
        self.stop = stop or threading.Event()
        self.started = time.monotonic()
        self.bound = 0.0
        self._active: cp_model.CpSolver | None = None
        self._lock = threading.Lock()
        self.rng = random.Random(self.options.random_seed)

    # ----- plumbing -----
    def request_stop(self) -> None:
        """Stop as soon as possible, keeping the best solution found."""
        self.stop.set()
        with self._lock:
            if self._active:
                self._active.stop_search()

    def remaining(self) -> float:
        return self.options.time_limit_seconds - (time.monotonic() - self.started)

    def _solve(
        self, model: cp_model.CpModel, limit: float,
        callback: cp_model.CpSolverSolutionCallback | None = None, workers: int | None = None,
    ) -> tuple[cp_model.CpSolver, Any]:
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(0.5, limit)
        solver.parameters.num_workers = workers or self.options.num_workers
        solver.parameters.random_seed = self.options.random_seed
        solver.parameters.relative_gap_limit = self.options.optimality_gap
        with self._lock:
            self._active = solver
        try:
            status = solver.solve(model, callback)
        finally:
            with self._lock:
                self._active = None
        return solver, status

    # ----- phase A -----
    def build_time_model(self) -> ModelContext:
        ctx = ModelContext(self.problem, self.constraints, self.locked, self.reference)
        for constraint in self.constraints:
            constraint.post(ctx)
        ctx.minimise()
        return ctx

    @staticmethod
    def _times(ctx: ModelContext, solver: cp_model.CpSolver, model: cp_model.CpModel | None = None) -> dict[str, Placement]:
        out = {}
        for sid, variables in ctx.starts.items():
            for (day, slot), var in variables.items():
                target = var if model is None else model.get_bool_var_from_proto_index(var.index)
                if solver.boolean_value(target):
                    out[sid] = Placement(day, slot)
        return out

    @staticmethod
    def _hint(model: cp_model.CpModel, ctx: ModelContext, hint: Mapping[str, Placement]) -> None:
        model.clear_hints()  # type: ignore[no-untyped-call]
        for sid, p in hint.items():
            for key, var in ctx.starts.get(sid, {}).items():
                model.add_hint(model.get_bool_var_from_proto_index(var.index), key == (p.day, p.slot))

    # ----- phase B -----
    def assign_rooms(
        self,
        times: Mapping[str, Placement],
        keep: Mapping[str, str | None] | None = None,
        limit: float = 10,
        workers: int | None = None,
    ) -> tuple[dict[str, Placement], list[str]]:
        """Give each placed session a room. Returns the placements and the sessions left without room."""
        problem = self.problem
        keep = keep or {}
        candidates: dict[str, list[str]] = {}
        for sid, p in times.items():
            start, end = problem.interval(sid, p)
            wanted = keep.get(sid) or (self.locked[sid].room_id if sid in self.locked else None)
            domain = [wanted] if wanted else list(problem.room_domain[sid])
            candidates[sid] = [r for r in domain if problem.rooms[r].available(p.day, start, end)]
        ctx = RoomContext(problem, times, candidates, self.reference)
        missing = {}
        usage: dict[tuple[str, str, int], list[Any]] = {}
        for sid, p in times.items():
            start, end = problem.interval(sid, p)
            missing[sid] = ctx.model.new_bool_var(f"missing_{sid}")
            ctx.model.add_exactly_one([*ctx.y[sid].values(), missing[sid]])
            ctx.penalize("H01", missing[sid], MISSING_ROOM_PENALTY)
            for a, b in problem.segments[p.day]:
                if start <= a and b <= end:
                    for rid, var in ctx.y[sid].items():
                        usage.setdefault((rid, p.day, a), []).append(var)
        for literals in usage.values():
            if len(literals) > 1:
                ctx.model.add_at_most_one(literals)
        for constraint in self.constraints:
            constraint.post_rooms(ctx)
        for sid in times:
            preferred = problem.sessions[sid].preferred_room_id
            for rid, var in ctx.y[sid].items():
                if preferred and rid != preferred:
                    ctx.penalize("PREF", var, 1)
        ctx.minimise()
        solver, status = self._solve(ctx.model, limit, workers=workers)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return dict(times), list(times)
        result, unplaced = {}, []
        for sid, p in times.items():
            room = next((r for r, v in ctx.y[sid].items() if solver.boolean_value(v)), None)
            if room is None:
                unplaced.append(sid)
            result[sid] = Placement(p.day, p.slot, room)
        return result, unplaced

    # ----- scoring -----
    def evaluate(self, assignments: Mapping[str, Placement]) -> Report:
        return IncrementalValidator(
            self.problem, self.constraints, dict(assignments), self.locked, self.reference
        ).report()

    # ----- pipeline -----
    def solve(self, hint: Mapping[str, Placement] | None = None) -> SolveResult:
        limit = self.options.time_limit_seconds
        ctx = self.build_time_model()
        base = ctx.model.clone()  # phase C starts from the model without phase-A cuts
        if hint:
            self._hint(ctx.model, ctx, hint)

        assignments: dict[str, Placement] = {}
        for attempt in range(5):
            budget = min(limit * 0.35, max(2.0, self.remaining() - 2))
            solver, status = self._solve(ctx.model, budget, _Progress(self.emit, "A", self.started))
            if status == cp_model.INFEASIBLE:
                return SolveResult("INFEASIBLE", elapsed=time.monotonic() - self.started,
                                   message="Les contraintes dures sont incompatibles.")
            if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                state = "CANCELLED" if self.stop.is_set() else "FAILED"
                return SolveResult(state, elapsed=time.monotonic() - self.started,
                                   message="Aucune solution trouvée dans le temps imparti.")
            self.bound = solver.best_objective_bound
            times = self._times(ctx, solver)
            self.emit({"phase": "B", "elapsed": round(time.monotonic() - self.started, 2)})
            assignments, unplaced = self.assign_rooms(times, limit=min(10.0, max(2.0, limit * 0.1)))
            if not unplaced or attempt == 4 or self.stop.is_set():
                break
            self._add_room_cuts(ctx, times, unplaced)
            self._hint(ctx.model, ctx, times)

        report = self.evaluate(assignments)
        phase_a_score = score(report)
        assignments, report, improvements = self._lns(ctx, base, assignments, report)
        return SolveResult(
            "SUCCEEDED" if not self.stop.is_set() else "CANCELLED",
            assignments, report, phase_a_score, time.monotonic() - self.started, self.bound, improvements,
        )

    def _add_room_cuts(self, ctx: ModelContext, times: Mapping[str, Placement], unplaced: list[str]) -> None:
        """Forbid the exact room-hungry combination that phase B could not serve."""
        for sid in unplaced:
            p = times[sid]
            start, end = self.problem.interval(sid, p)
            rooms = set(self.problem.room_domain[sid])
            clash = [
                other for other, q in times.items()
                if q.day == p.day and rooms & set(self.problem.room_domain[other])
                and self.problem.interval(other, q)[0] < end and start < self.problem.interval(other, q)[1]
            ]
            literals = [ctx.starts[o][(times[o].day, times[o].slot)] for o in clash]
            ctx.model.add(sum(literals) <= len(literals) - 1)

    # ----- phase C -----
    def _neighbourhood(self, turn: int, report: Report, size: int) -> set[str]:
        problem = self.problem
        free: set[str] = set()
        kind = ("worst", "promotion", "teacher", "day", "worst")[turn % 5]
        current = self._current
        if kind == "worst":
            costly = sorted((v for v in report.violations if v.penalty or v.severity == "HARD"),
                            key=lambda v: (v.severity != "HARD", -v.penalty))
            pool = costly[: max(20, len(costly) // 3)]
            self.rng.shuffle(pool)
            for v in pool:
                free.update(v.sessions)
                if len(free) >= size:
                    break
        elif kind == "promotion" and problem.sessions_of_promotion:
            pid = self.rng.choice(sorted(problem.sessions_of_promotion))
            family = [pid] + [b for a, b in problem.links if a == pid] + [a for a, b in problem.links if b == pid]
            self.rng.shuffle(family)
            for p in family:
                free.update(problem.sessions_of_promotion.get(p, ()))
                if len(free) >= size:
                    break
        elif kind == "teacher" and problem.sessions_of_teacher:
            teachers = sorted(problem.sessions_of_teacher)
            self.rng.shuffle(teachers)
            for tid in teachers:
                free.update(problem.sessions_of_teacher[tid])
                if len(free) >= size:
                    break
        else:
            days = self.rng.sample(list(problem.days), k=min(2, len(problem.days)))
            free = {sid for sid, p in current.items() if p.day in days}
        if len(free) > size * 1.5:
            free = set(self.rng.sample(sorted(free), int(size * 1.5)))
        while len(free) < size // 2 and len(free) < len(problem.sessions):
            free.add(self.rng.choice(sorted(problem.sessions)))
        return free

    def _lns(
        self, ctx: ModelContext, base: cp_model.CpModel, assignments: dict[str, Placement], report: Report
    ) -> tuple[dict[str, Placement], Report, int]:
        best, best_report, improvements = dict(assignments), report, 0
        size = max(12, len(self.problem.sessions) // 6)
        final_pass = min(6.0, self.options.time_limit_seconds * 0.08)
        for turn in range(self.options.lns_rounds):
            if self.stop.is_set() or self.remaining() < final_pass + 1 or score(best_report) <= self.bound:
                break
            self._current = best
            free = self._neighbourhood(turn, best_report, size) - set(self.locked)
            model = base.clone()
            for sid, p in best.items():
                if sid not in free:
                    var = ctx.starts[sid].get((p.day, p.slot))
                    if var is not None:
                        model.add(model.get_bool_var_from_proto_index(var.index) == 1)
            self._hint(model, ctx, best)
            solver, status = self._solve(model, min(4.0, self.remaining() - 1))
            if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                continue
            # Grow neighbourhoods that are solved to optimality, shrink those that time out.
            size = min(len(self.problem.sessions), size + 4) if status == cp_model.OPTIMAL else max(12, size - 4)
            times = self._times(ctx, solver, model)
            # Sessions that did not move keep their room: the room model stays tiny.
            keep = {sid: p.room_id for sid, p in best.items() if times[sid] == Placement(p.day, p.slot)}
            candidate, unplaced = self.assign_rooms(times, keep=keep, limit=1.0)
            if unplaced:
                candidate, unplaced = self.assign_rooms(times, limit=2.0)
            if unplaced:
                continue
            candidate_report = self.evaluate(candidate)
            if score(candidate_report) < score(best_report):
                best, best_report = candidate, candidate_report
                improvements += 1
                self.emit({"phase": "C", "objective": score(best_report), "bound": self.bound,
                           "elapsed": round(time.monotonic() - self.started, 2), "solutions": improvements,
                           "round": turn + 1})
        if not self.stop.is_set() and self.remaining() > 1:
            times = {sid: Placement(p.day, p.slot) for sid, p in best.items()}
            candidate, unplaced = self.assign_rooms(times, limit=min(final_pass, self.remaining()))
            if not unplaced:
                candidate_report = self.evaluate(candidate)
                if score(candidate_report) < score(best_report):
                    best, best_report = candidate, candidate_report
        return best, best_report, improvements
