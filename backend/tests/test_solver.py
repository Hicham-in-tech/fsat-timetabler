"""Differential tests (validator ↔ CP-SAT), engine, repair, pre-checks and diagnosis."""

import threading
from random import Random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from ortools.sat.python import cp_model

from app.domain.constraints.registry import ConstraintSet, Setting, registry
from app.domain.problem import Placement, Window
from app.domain.validator import IncrementalValidator
from app.solver.context import ModelContext, RoomContext
from app.solver.diagnosis import diagnose
from app.solver.engine import Engine, SolverOptions, score
from app.solver.prechecks import run_prechecks
from app.solver.repair import repair
from tests.factory import H, only, problem, random_problem, random_times, room, selected, session, teacher

TIME_SOFT = ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S13", "S14", "S15", "S16",
             "H08", "H09", "H11", "H13", "H16"]
ROOM_SOFT = ["S11", "S12", "S14"]
SOFTENED = {  # parameters that make each rule bite on small instances
    "H08": {"max_slots_per_day": 2},
    "H09": {"max_consecutive_slots": 1},
    "H11": {"blocked": [{"day": "MON", "slot_index": 1}], "forbid_saturday_afternoon": True},
    "S10": {"max_sessions_per_module_per_day": 1},
    "S15": {"max_consecutive": 1},
}


def soft_profile(codes: list[str]) -> ConstraintSet:
    return selected({c: ("SOFT", registry()[c].default_weight or 10, SOFTENED.get(c, {})) for c in codes})


def with_preferences(seed: int):
    from dataclasses import replace

    from app.domain.problem import Preference

    p = random_problem(seed)
    prefs = (Preference("AVOID_DAY", day="MON"), Preference("PREFERRED_SLOT", slot_index=2))
    teachers = {tid: replace(t, preferences=prefs) for tid, t in p.teachers.items()}
    return replace(p, teachers=teachers)


@pytest.mark.parametrize("code", TIME_SOFT)
def test_solver_penalty_equals_validator_penalty(code: str) -> None:
    """With every start fixed, the CP-SAT objective must be exactly what the validator counts."""
    for seed in range(12):
        p = with_preferences(seed)
        constraints = soft_profile([code])
        times = random_times(p, seed + 100)
        reference = random_times(p, seed + 200)
        ctx = ModelContext(p, constraints, {}, reference)
        for constraint in constraints:
            constraint.post(ctx)
        ctx.minimise()
        for sid, placement in times.items():
            ctx.model.add_exactly_one(ctx.starts[sid].values())
            ctx.model.add(ctx.starts[sid][(placement.day, placement.slot)] == 1)
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        assert solver.solve(ctx.model) == cp_model.OPTIMAL
        expected = IncrementalValidator(p, constraints, times, reference=reference).report().soft_penalty
        assert round(solver.objective_value) == expected, f"seed {seed}"


@pytest.mark.parametrize("code", ROOM_SOFT)
def test_room_phase_penalty_equals_validator_penalty(code: str) -> None:
    for seed in range(12):
        p = random_problem(seed)
        constraints = soft_profile([code])
        rng = Random(seed)
        times = random_times(p, seed)
        chosen = {sid: Placement(t.day, t.slot, rng.choice(p.room_domain[sid])) for sid, t in times.items()}
        reference = {sid: Placement(t.day, t.slot, rng.choice(p.room_domain[sid])) for sid, t in times.items()}
        ctx = RoomContext(p, times, {sid: list(p.room_domain[sid]) for sid in times}, reference)
        for constraint in constraints:
            constraint.post_rooms(ctx)
        ctx.minimise()
        for sid, placement in chosen.items():
            ctx.model.add_exactly_one(ctx.y[sid].values())
            ctx.model.add(ctx.y[sid][placement.room_id] == 1)
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        assert solver.solve(ctx.model) == cp_model.OPTIMAL
        expected = IncrementalValidator(p, constraints, chosen, reference=reference).report().soft_penalty
        assert round(solver.objective_value) == expected, f"seed {seed}"


def test_fifty_seeds_solve_without_hard_violations() -> None:
    constraints = ConstraintSet()
    for seed in range(50):
        p = random_problem(seed)
        result = Engine(p, constraints, SolverOptions(time_limit_seconds=2, num_workers=4, lns_rounds=0)).solve()
        assert result.status == "SUCCEEDED", f"seed {seed}: {result.message}"
        assert result.report and result.report.hard_count == 0, f"seed {seed}: {result.report.violations}"
        assert set(result.assignments) == set(p.sessions)


def test_engine_improves_emits_progress_and_keeps_locks() -> None:
    p = random_problem(3)
    constraints = ConstraintSet()
    day, slot = p.all_starts("s0")[7]
    locked = {"s0": Placement(day, slot)}
    events: list[dict] = []
    options = SolverOptions(time_limit_seconds=8, num_workers=4, lns_rounds=30, optimality_gap=0)
    engine = Engine(p, constraints, options, locked=locked, progress=events.append)
    result = engine.solve(hint=random_times(p, 1))
    assert result.status == "SUCCEEDED"
    assert (result.assignments["s0"].day, result.assignments["s0"].slot) == (day, slot)
    assert score(result.report) <= result.phase_a_score
    assert {"B"} <= {e["phase"] for e in events}


def test_engine_reports_infeasibility_and_cancellation() -> None:
    crowded = problem([session(f"s{i}") for i in range(31)])  # one teacher, 30 weekly slots
    result = Engine(crowded, only("H01"), SolverOptions(time_limit_seconds=5)).solve()
    assert result.status == "SUCCEEDED"  # without H02 everything fits
    constraints = selected({"H01": (None, None, {}), "H02": (None, None, {})})
    assert Engine(crowded, constraints, SolverOptions(time_limit_seconds=10)).solve().status == "INFEASIBLE"
    stop = threading.Event()
    stop.set()
    engine = Engine(random_problem(1), ConstraintSet(), SolverOptions(time_limit_seconds=3), stop=stop)
    engine.request_stop()
    assert engine.solve().status in ("CANCELLED", "FAILED")


def test_room_phase_cuts_times_that_lack_a_room() -> None:
    p = problem([session("a"), session("b", teachers=("T2",), promos=("P2",))], rooms=[room("R1")])
    result = Engine(p, ConstraintSet(), SolverOptions(time_limit_seconds=5)).solve()
    a, b = result.assignments["a"], result.assignments["b"]
    assert result.report.hard_count == 0 and (a.day, a.slot) != (b.day, b.slot)
    placements, unplaced = Engine(p, ConstraintSet()).assign_rooms({"a": Placement("MON", 1),
                                                                    "b": Placement("MON", 1)})
    assert len(unplaced) == 1 and len(placements) == 2


# --------------------------------------------------------------------------- repair
def test_repair_moves_as_little_as_possible() -> None:
    p = problem([session("a"), session("b"), session("c", teachers=("T2",), promos=("P2",))])
    constraints = ConstraintSet()
    current = {"a": Placement("MON", 1, "R1"), "b": Placement("MON", 2, "R1"), "c": Placement("TUE", 1, "R2")}
    result = repair(p, constraints, current, "a", Placement("MON", 2, "R1"))
    assert result.ok, result.message_fr
    moved = {change.session_id for change in result.changes}
    assert "a" in moved and "c" not in moved
    after = current | {c.session_id: c.after for c in result.changes}
    assert IncrementalValidator(p, constraints, after).report().hard_count == 0


def test_repair_reports_when_impossible() -> None:
    p = problem([session("a"), session("b")])
    current = {"a": Placement("MON", 1, "R1"), "b": Placement("MON", 2, "R1")}
    result = repair(p, ConstraintSet(), current, "a", Placement("MON", 2, "R1"), locked={"b": current["b"]})
    assert not result.ok and result.message_fr


# --------------------------------------------------------------------------- pre-checks and diagnosis
def test_prechecks_find_impossible_data() -> None:
    busy = teacher("T1", unavailable=tuple(Window(d, 0, 24 * H) for d in ("MON", "TUE", "WED", "THU", "FRI", "SAT")))
    p = problem([session("a"), session("b", teachers=("T2",), room_types=frozenset({"INFO"}))], teachers=[busy])
    errors = [f for f in run_prechecks(p, ConstraintSet()) if f.severity == "ERROR"]
    assert {f.code for f in errors} and all(f.message_fr and f.as_dict()["actions_fr"] is not None for f in errors)
    overloaded = problem([session(f"s{i}") for i in range(31)])
    assert any("Pr. T1" in f.message_fr for f in run_prechecks(overloaded, ConstraintSet()))


def test_hard_h13_impossibility_is_explained() -> None:
    sessions = [session(f"a{i}", teachers=(f"A{i % 8}",)) for i in range(16)]
    sessions += [session(f"b{i}", teachers=(f"B{i % 8}",), promos=("P2",)) for i in range(15)]
    p = problem(sessions, links=(("P1", "P2"),))
    constraints = ConstraintSet().with_overrides(H13=Setting(True, "HARD", 0, {}))
    messages = [f.message_fr for f in run_prechecks(p, constraints) if f.code == "H13"]
    assert messages and "31" in messages[0]


def test_diagnosis_names_the_conflicting_rules() -> None:
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    almost = teacher("T1", unavailable=tuple(Window(d, 10 * H, 24 * H) for d in days))
    p = problem([session(f"s{i}", promos=(f"P{i}",)) for i in range(7)], teachers=[almost])
    findings = diagnose(p, ConstraintSet())
    assert findings and all(f.message_fr for f in findings)


# --------------------------------------------------------------------------- incremental validator
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(seed=st.integers(0, 20), moves=st.lists(st.tuples(st.integers(0, 13), st.integers(0, 29), st.integers(0, 3)),
                                               max_size=12))
def test_incremental_validator_matches_a_fresh_one(seed, moves) -> None:
    p = random_problem(seed)
    constraints = ConstraintSet()
    validator = IncrementalValidator(p, constraints, random_times(p, seed))
    for index, start, r in moves:
        sid = f"s{index}"
        starts = p.all_starts(sid)
        day, slot = starts[start % len(starts)]
        target = Placement(day, slot, list(p.rooms)[r])
        before = validator.report()
        predicted = validator.validate_move(sid, target)
        previous = validator.apply(sid, target)
        after = validator.report()
        assert after.soft_penalty - before.soft_penalty == predicted.delta
        fresh = IncrementalValidator(p, constraints, dict(validator.state.assignments)).report()
        assert sorted(v.identity for v in after.violations) == sorted(v.identity for v in fresh.violations)
        validator.apply(sid, previous)
        restored = validator.report()
        assert sorted(v.identity for v in restored.violations) == sorted(v.identity for v in before.violations)
        validator.apply(sid, target)


def test_heatmap_rooms_and_report() -> None:
    reserved = room("R2", external=(Window("MON", 8 * H, 10 * H, "FLSH"),))
    closed = room("R3", closed=(Window("MON", 8 * H, 10 * H),))
    p = problem([session("a", duration=2, preferred_room_id="R1"), session("b", teachers=("T2",))],
                rooms=[room("R1"), reserved, closed, room("R4", type_code="INFO")])
    p = problem([session("a", duration=2, preferred_room_id="R1", room_types=frozenset({"TD"})),
                 session("b", teachers=("T2",))], rooms=list(p.rooms.values()))
    validator = IncrementalValidator(p, ConstraintSet(), {"b": Placement("MON", 1, "R1")})
    assert validator.room_blocker("a", "R1", "MON", 1).startswith("occupée")
    assert validator.room_blocker("a", "R2", "MON", 1) == "réservée FLSH"
    assert validator.room_blocker("a", "R3", "MON", 1) == "fermée"
    assert validator.room_blocker("a", "R4", "MON", 1) == "type de salle non accepté"
    assert validator.best_room("a", "TUE", 1) == "R1"
    cells = {(c.day, c.slot_index): c for c in validator.heatmap("a")}
    assert cells[("MON", 3)].status == "OUT"
    assert cells[("MON", 1)].status == "HARD" and cells[("MON", 1)].reasons_fr
    assert {c.status for c in cells.values()} <= {"OK", "DEGRADE", "HARD", "OUT"}
    assert validator.report().by_constraint()["H01"]["hard"] == 1
    assert validator.violations_of("a")


def test_diagnosis_searches_for_a_core_when_prechecks_pass() -> None:
    """Two teachers only free on Monday morning, same students: each load is fine, together they clash."""
    days = ("TUE", "WED", "THU", "FRI", "SAT")
    windows = (*(Window(d, 0, 24 * H) for d in days), Window("MON", 10 * H, 24 * H))
    p = problem([session("a"), session("b", teachers=("T2",)), session("c", teachers=("T3",), promos=("P2",))],
                teachers=[teacher("T1", unavailable=windows), teacher("T2", unavailable=windows)])
    assert not [f for f in run_prechecks(p, ConstraintSet()) if f.severity == "ERROR"]
    findings = diagnose(p, ConstraintSet())
    text = " ".join(f.message_fr for f in findings)
    assert "Pr. T1" in text and "Pr. T2" in text and "Pr. T3" not in text


def test_diagnosis_of_a_feasible_problem_finds_nothing_blocking() -> None:
    findings = diagnose(problem([session("a")]), ConstraintSet())
    assert not [f for f in findings if f.severity == "ERROR"]
