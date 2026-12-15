"""Minimal-perturbation repair after a forced move."""

from collections.abc import Mapping
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.domain.constraints.base import SOFT
from app.domain.constraints.registry import ConstraintSet, Setting
from app.domain.problem import Placement, Problem
from app.domain.validator import IncrementalValidator
from app.solver.engine import Engine, SolverOptions


@dataclass(frozen=True)
class Change:
    session_id: str
    before: Placement | None
    after: Placement


@dataclass(frozen=True)
class RepairResult:
    ok: bool
    changes: tuple[Change, ...] = ()
    delta: int = 0
    radius: int = 0
    message_fr: str = ""


def _neighbourhood(
    problem: Problem, validator: IncrementalValidator, sid: str, target: Placement, radius: int
) -> set[str]:
    current = validator.state.assignments
    conflicting = {s for v in validator.validate_move(sid, target).hard for s in v.sessions} - {sid}
    free = set(conflicting)
    if radius >= 2:
        moved = {sid, *conflicting}
        teachers = {t for s in moved for t in problem.sessions[s].teacher_ids}
        cohorts = {c for s in moved for c in problem.cohorts_of[s]}
        for other, p in current.items():
            s = problem.sessions[other]
            if p.day == target.day and (teachers & set(s.teacher_ids) or cohorts & set(problem.cohorts_of[other])
                                        or p.room_id == target.room_id):
                free.add(other)
    if radius >= 3:
        promos = {p for s in {sid, *conflicting} for p in problem.sessions[s].promotion_ids}
        promos |= {b for a, b in problem.links if a in promos} | {a for a, b in problem.links if b in promos}
        teachers = {t for s in {sid, *conflicting} for t in problem.sessions[s].teacher_ids}
        free |= {s for p in promos for s in problem.sessions_of_promotion.get(p, ())}
        free |= {s for t in teachers for s in problem.sessions_of_teacher.get(t, ())}
    free.discard(sid)
    return free


def repair(
    problem: Problem,
    constraints: ConstraintSet,
    assignments: Mapping[str, Placement],
    session_id: str,
    target: Placement,
    locked: Mapping[str, Placement] | None = None,
    radius: int | None = None,
    time_limit: float = 5,
) -> RepairResult:
    """Keep ``session_id`` on ``target`` and move as few other sessions as possible."""
    s14 = constraints.get("S14")
    constraints = constraints.with_overrides(
        S14=Setting(True, SOFT, s14.weight if s14 else 500, s14.params.model_dump() if s14 else {}))
    locked = dict(locked or {})
    validator = IncrementalValidator(problem, constraints, dict(assignments), locked)
    before_hard = {v.identity for v in validator.report().violations if v.severity == "HARD"}
    before_score = validator.report().soft_penalty
    reference = dict(assignments)
    reference.pop(session_id, None)

    for ring in [radius] if radius else [1, 2, 3]:
        free = _neighbourhood(problem, validator, session_id, target, ring) - set(locked)
        fixed = {sid: p for sid, p in assignments.items() if sid not in free and sid != session_id}
        engine = Engine(problem, constraints, SolverOptions(time_limit_seconds=time_limit),
                        locked={**locked, session_id: target}, reference=reference)
        ctx = engine.build_time_model()
        for sid, p in fixed.items():
            var = ctx.starts[sid].get((p.day, p.slot))
            if var is not None:
                ctx.model.add(var == 1)
        engine._hint(ctx.model, ctx, reference)
        solver, status = engine._solve(ctx.model, time_limit / 2)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        times = engine._times(ctx, solver)
        keep = {sid: p.room_id for sid, p in fixed.items()}
        placed, unplaced = engine.assign_rooms(times, keep=keep, limit=time_limit / 2)
        if unplaced:
            continue
        check = IncrementalValidator(problem, constraints, placed, locked)
        report = check.report()
        # Pre-existing conflicts elsewhere are not the repair's business; new ones are not acceptable.
        if any(v.severity == "HARD" and v.identity not in before_hard for v in report.violations):
            continue
        changes = tuple(Change(sid, assignments.get(sid), p)
                        for sid, p in placed.items() if assignments.get(sid) != p)
        return RepairResult(True, changes, report.soft_penalty - before_score, ring)
    return RepairResult(False, message_fr="Aucune réparation trouvée : ce créneau impose trop de changements.")
