"""Every rule: satisfied, violated and boundary case, as seen by the real-time validator."""

import pytest

from app.domain.constraints.registry import ConstraintSet, catalog, registry
from app.domain.problem import Placement, Preference, Window
from app.domain.time_grid import parse_time
from tests.factory import H, only, problem, promotion, room, session, teacher, violations


def pair(**second):
    return problem([session("a"), session("b", **second)])


# --------------------------------------------------------------------------- H01–H16
def test_h01_placed_once() -> None:
    p, c = problem([session("a")]), only("H01")
    assert violations(p, c, {"a": ("MON", 1, "R1")}) == []
    assert "créneau" in violations(p, c, {})[0].message_fr
    assert "salle" in violations(p, c, {"a": ("MON", 1)})[0].message_fr


def test_h01_rescue_mode_is_soft() -> None:
    found = violations(problem([session("a")]), only("H01", allow_unassigned=True, unassigned_penalty=77), {})
    assert (found[0].severity, found[0].penalty) == ("SOFT", 77)


def test_h02_teacher_overlap() -> None:
    p, c = pair(promos=("P2",)), only("H02")
    assert violations(p, c, {"a": ("MON", 1), "b": ("MON", 2)}) == []
    assert violations(p, c, {"a": ("MON", 1), "b": ("TUE", 1)}) == []
    assert "Pr. T1" in violations(p, c, {"a": ("MON", 1), "b": ("MON", 1)})[0].message_fr


def test_h02_overlap_is_computed_in_minutes_across_grids() -> None:
    p = problem([session("a"), session("b", promos=("M1",), grid="MASTER")],
                promotions=[promotion("P1"), promotion("M1", grid="MASTER")])
    c = only("H02")
    # Licence 10:00–11:45 meets Master 08:30–10:15 although the slot indexes differ.
    assert violations(p, c, {"a": ("MON", 2), "b": ("MON", 1)})
    assert not violations(p, c, {"a": ("MON", 4), "b": ("MON", 2)})


def test_h03_audience_overlap() -> None:
    c = only("H03")
    p = pair(teachers=("T2",))
    assert violations(p, c, {"a": ("MON", 1), "b": ("MON", 1)})
    assert not violations(p, c, {"a": ("MON", 1), "b": ("MON", 2)})
    split = problem([session("a", groups=("P1-G1",)), session("b", teachers=("T2",), groups=("P1-G2",))])
    assert not violations(split, c, {"a": ("MON", 1), "b": ("MON", 1)})  # parallel groups


def test_h04_room_overlap_and_external_reservation() -> None:
    c = only("H04")
    reserved = room("R9", external=(Window("TUE", 8 * H, 12 * H, "FLSH"),))
    p = problem([session("a"), session("b", teachers=("T2",), promos=("P2",))], rooms=[room("R1"), reserved])
    assert not violations(p, c, {"a": ("MON", 1, "R1"), "b": ("MON", 2, "R1")})
    assert violations(p, c, {"a": ("MON", 1, "R1"), "b": ("MON", 1, "R1")})
    assert "FLSH" in violations(p, c, {"a": ("TUE", 1, "R9")})[0].message_fr
    assert not violations(p, c, {"a": ("TUE", 4, "R9")})  # after the reservation


def test_h05_room_availability() -> None:
    closed = room("R1", closed=(Window("MON", 8 * H, 10 * H),))
    opening = room("R2", open=(Window("MON", 8 * H, 12 * H),))
    p, c = problem([session("a")], rooms=[closed, opening]), only("H05")
    assert violations(p, c, {"a": ("MON", 1, "R1")})
    assert not violations(p, c, {"a": ("MON", 2, "R1")})
    assert not violations(p, c, {"a": ("MON", 1, "R2")})
    assert violations(p, c, {"a": ("MON", 4, "R2")})


@pytest.mark.parametrize(("spec", "expected"), [
    ({}, None),
    ({"type_code": "INFO"}, "type de salle"),
    ({"capacity": 10}, "capacité"),
    ({"capacity": 10, "capacity_estimated": True}, None),
    ({"active": False}, "réservable"),
])
def test_h06_room_compatibility(spec, expected) -> None:
    p = problem([session("a", room_types=frozenset({"TD"}), headcount=30)], rooms=[room("R1", **spec)])
    found = violations(p, only("H06"), {"a": ("MON", 1, "R1")})
    assert (not found) if expected is None else expected in found[0].message_fr


def test_h06_equipment_and_fixed_room() -> None:
    rooms = [room("R1", equipment=frozenset({"PROJECTOR"})), room("R2")]
    needs = problem([session("a", equipment=frozenset({"PROJECTOR"}))], rooms=rooms)
    assert needs.room_domain["a"] == ("R1",)
    fixed = problem([session("a", fixed_room_id="R2")], rooms=rooms)
    assert fixed.room_domain["a"] == ("R2",)


def test_h07_unavailability_and_strict_preferences() -> None:
    c = only("H07")
    busy = teacher("T1", unavailable=(Window("MON", 8 * H, 10 * H, "réunion"),))
    p = problem([session("a")], teachers=[busy])
    assert "réunion" in violations(p, c, {"a": ("MON", 1)})[0].message_fr
    assert not violations(p, c, {"a": ("MON", 2)})  # starts when the window ends
    for preference, bad, good in [
        (Preference("AVOID_DAY", day="TUE", strict=True), ("TUE", 1), ("MON", 1)),
        (Preference("AVOID_SLOT", slot_index=1, strict=True), ("WED", 1), ("WED", 2)),
        (Preference("PREFERRED_DAY", day="FRI", strict=True), ("MON", 1), ("FRI", 1)),
    ]:
        p = problem([session("a")], teachers=[teacher("T1", preferences=(preference,))])
        assert violations(p, c, {"a": bad}) and not violations(p, c, {"a": good})


def test_h08_max_per_day() -> None:
    p = problem([session(f"s{i}", teachers=(f"T{i}",)) for i in range(5)])
    c = only("H08", "HARD", max_slots_per_day=4)
    four = {f"s{i}": ("MON", i + 1) for i in range(4)}
    assert not violations(p, c, four | {"s4": ("TUE", 1)})
    assert violations(p, c, four | {"s4": ("MON", 5)})
    soft = violations(p, only("H08", "SOFT", 10, max_slots_per_day=3), four)
    assert soft[0].penalty == 10
    limited = problem([session("a"), session("b", teachers=("T2",))],
                      promotions=[promotion("P1", max_slots_per_day=1)])
    assert violations(limited, c, {"a": ("MON", 1), "b": ("MON", 4)})


def test_h09_consecutive_slots() -> None:
    p = problem([session(f"s{i}", teachers=(f"T{i}",)) for i in range(4)])
    c = only("H09", "HARD", max_consecutive_slots=3)
    assert not violations(p, c, {"s0": ("MON", 1), "s1": ("MON", 2), "s2": ("MON", 3), "s3": ("MON", 5)})
    assert violations(p, c, {f"s{i}": ("MON", i + 1) for i in range(4)})


def test_h09_master_lunch_break_resets_the_run() -> None:
    p = problem([session(f"s{i}", teachers=(f"T{i}",), grid="MASTER") for i in range(4)],
                promotions=[promotion("P1", grid="MASTER")])
    c = only("H09", "HARD", max_consecutive_slots=2)
    assert not violations(p, c, {f"s{i}": ("MON", i + 1) for i in range(4)})


def test_h10_long_sessions_stay_in_one_half_day() -> None:
    p, c = problem([session("a", duration=2)]), only("H10")
    assert not violations(p, c, {"a": ("MON", 1)})
    assert violations(p, c, {"a": ("MON", 3)})  # would cross into the afternoon
    assert violations(p, only("H10", midday_slot_enabled=False), {"a": ("MON", 2)})


def test_h11_blocked_slots() -> None:
    c = only("H11", blocked=[{"day": "FRI", "slot_index": 3, "label": "prière"}], forbid_saturday_afternoon=True)
    p = problem([session("a")])
    assert not violations(p, c, {"a": ("FRI", 2)})
    assert "prière" in violations(p, c, {"a": ("FRI", 3)})[0].message_fr
    assert violations(p, c, {"a": ("SAT", 4)})
    assert not violations(p, c, {"a": ("SAT", 1)})
    closed = problem([session("a")], days_without_afternoon=frozenset({"WED"}))
    assert violations(closed, only("H11"), {"a": ("WED", 4)})


def test_h12_locked_session() -> None:
    p, c = problem([session("a")]), only("H12")
    locked = {"a": Placement("MON", 1, "R1")}
    assert not violations(p, c, {"a": ("MON", 1, "R1")}, locked=locked)
    assert violations(p, c, {"a": ("MON", 2, "R1")}, locked=locked)
    assert violations(p, c, {"a": ("MON", 1, "R2")}, locked=locked)
    assert not violations(p, c, {"a": ("MON", 1, "R2")}, locked={"a": Placement("MON", 1)})


def test_h13_linked_promotions() -> None:
    sessions = [session("a"), session("b", teachers=("T2",), promos=("P2",), kind="TD")]
    p = problem(sessions, links=(("P1", "P2"),))
    assert violations(p, only("H13", "HARD"), {"a": ("MON", 1), "b": ("MON", 1)})
    assert not violations(p, only("H13", "HARD"), {"a": ("MON", 1), "b": ("MON", 2)})
    assert violations(p, only("H13", "SOFT", 7), {"a": ("MON", 1), "b": ("MON", 1)})[0].penalty == 7
    assert not violations(p, only("H13", scope="cm_only"), {"a": ("MON", 1), "b": ("MON", 1)})
    assert not violations(p, only("H13", scope="modules_with_debt"), {"a": ("MON", 1), "b": ("MON", 1)})


def test_h13_shared_session_does_not_clash_with_itself() -> None:
    p = problem([session("a", promos=("P1", "P2"))], links=(("P1", "P2"),))
    assert not violations(p, only("H13", "HARD"), {"a": ("MON", 1)})


@pytest.mark.parametrize("code", ["H14", "H15"])
def test_structural_rules_never_report(code) -> None:
    p = pair(teachers=("T2",))
    for placed in ({}, {"a": ("MON", 1)}, {"a": ("MON", 1), "b": ("MON", 1)}):
        assert violations(p, only(code), placed) == []


def test_h16_lecture_first() -> None:
    p = problem([session("cm", module="M1"), session("td", module="M1", kind="TD", teachers=("T2",))])
    c = only("H16", "HARD")
    assert not violations(p, c, {"cm": ("MON", 1), "td": ("MON", 2)})
    assert violations(p, c, {"cm": ("TUE", 1), "td": ("MON", 2)})
    assert not violations(p, c, {"td": ("MON", 2)})  # nothing to compare with yet


# --------------------------------------------------------------------------- S01–S16
def test_s01_midday() -> None:
    p = problem([session("a"), session("b", teachers=("T2",))])
    c = only("S01", weight=300, max_midday_per_week=1, w_excess=2000)
    assert not violations(p, c, {"a": ("MON", 1)})
    assert [v.penalty for v in violations(p, c, {"a": ("MON", 3)})] == [300]
    assert sorted(v.penalty for v in violations(p, c, {"a": ("MON", 3), "b": ("TUE", 3)})) == [300, 300, 2000]


@pytest.mark.parametrize(("code", "bad", "good"), [
    ("S02", ("SAT", 1), ("FRI", 1)),
    ("S03", ("SAT", 4), ("SAT", 1)),
    ("S16", ("MON", 5), ("MON", 4)),
])
def test_start_based_penalties(code, bad, good) -> None:
    p = problem([session("a")], promotions=[promotion("P1", semester=1)])
    c = only(code, weight=9)
    assert violations(p, c, {"a": bad})[0].penalty == 9
    assert violations(p, c, {"a": good}) == []
    assert violations(p, c, {}) == []


def test_s04_teacher_module_clustering() -> None:
    p = problem([session("a", module="M1"), session("b", module="M1", kind="TD")])
    c = only("S04", weight=200, w_gap=80, w_extra_day=500, max_days_per_teacher_module=1)
    assert not violations(p, c, {"a": ("MON", 1), "b": ("MON", 2)})
    assert violations(p, c, {"a": ("MON", 1), "b": ("TUE", 1)})[0].penalty == 700
    assert violations(p, c, {"a": ("MON", 1), "b": ("MON", 4)})[0].penalty == 80  # midday is not a gap
    assert not violations(p, c, {"a": ("MON", 1)})


def test_s05_teacher_compactness() -> None:
    p = problem([session("a"), session("b")])
    c = only("S05", weight=60, w_gap=20)
    assert violations(p, c, {}) == []
    assert [v.penalty for v in violations(p, c, {"a": ("MON", 1), "b": ("MON", 2)})] == [60]
    assert [v.penalty for v in violations(p, c, {"a": ("MON", 1), "b": ("MON", 4)})] == [80]


def test_s06_preferences_weighted_by_priority() -> None:
    prefs = (Preference("PREFERRED_DAY", day="MON"), Preference("AVOID_SLOT", slot_index=5))
    p = problem([session("a")], teachers=[teacher("T1", priority=3, preferences=prefs)])
    c = only("S06", weight=40)
    assert not violations(p, c, {"a": ("MON", 1)})
    assert violations(p, c, {"a": ("TUE", 1)})[0].penalty == 160
    assert violations(p, c, {"a": ("MON", 5)})[0].penalty == 160
    override = teacher("T1", preferences=(Preference("PREFERRED_SLOT", slot_index=1, weight_override=7),))
    p = problem([session("a")], teachers=[override])
    assert violations(p, c, {"a": ("MON", 2)})[0].penalty == 7


def test_s07_gaps_and_s08_isolated() -> None:
    p = problem([session("a"), session("b", teachers=("T2",))])
    gaps = only("S07", weight=50)
    assert not violations(p, gaps, {"a": ("MON", 1), "b": ("MON", 2)})
    assert violations(p, gaps, {"a": ("MON", 2), "b": ("MON", 5)})[0].penalty == 50
    assert not violations(p, gaps, {"a": ("MON", 1), "b": ("TUE", 4)})
    lone = only("S08", weight=40)
    assert not violations(p, lone, {"a": ("MON", 1), "b": ("MON", 2)})
    assert len(violations(p, lone, {"a": ("MON", 1), "b": ("MON", 4)})) == 2
    assert not violations(p, lone, {})


def test_s09_lecture_and_tutorial_chained() -> None:
    p = problem([session("cm", module="M1"), session("td", module="M1", kind="TD", teachers=("T2",))])
    c = only("S09", weight=30)
    assert not violations(p, c, {"cm": ("MON", 1), "td": ("MON", 2)})
    assert not violations(p, c, {"cm": ("MON", 2), "td": ("MON", 1)})
    assert violations(p, c, {"cm": ("MON", 1), "td": ("MON", 4)})[0].penalty == 30


def test_s10_module_spread() -> None:
    p = problem([session(f"s{i}", module="M1", teachers=(f"T{i}",)) for i in range(3)])
    c = only("S10", weight=100, max_sessions_per_module_per_day=2)
    assert not violations(p, c, {"s0": ("MON", 1), "s1": ("MON", 2), "s2": ("TUE", 1)})
    assert violations(p, c, {f"s{i}": ("MON", i + 1) for i in range(3)})[0].penalty == 100


def test_s11_room_stability() -> None:
    p = problem([session("a", module="M1"), session("b", module="M1"), session("c", module="M2")])
    c = only("S11", weight=15, max_rooms_per_promotion=2, w_module=10)
    assert not violations(p, c, {"a": ("MON", 1, "R1"), "b": ("MON", 2, "R1"), "c": ("MON", 4, "R2")})
    assert [v.penalty for v in violations(p, c, {"a": ("MON", 1, "R1"), "b": ("MON", 2, "R2")})] == [10]
    spread = {"a": ("MON", 1, "R1"), "b": ("MON", 2, "R1"), "c": ("MON", 4, "R2")}
    tight = only("S11", weight=15, max_rooms_per_promotion=1, w_module=0)
    assert violations(p, tight, spread)[0].penalty == 15


def test_s12_room_size() -> None:
    p = problem([session("a", headcount=30)], rooms=[room("R1", 39), room("R2", 130)])
    c = only("S12", weight=1)
    assert not violations(p, c, {"a": ("MON", 1, "R1")})
    assert violations(p, c, {"a": ("MON", 1, "R2")})[0].penalty == 10
    assert not violations(p, c, {"a": ("MON", 1)})


def test_s13_daily_balance() -> None:
    p = problem([session(f"s{i}", teachers=(f"T{i}",)) for i in range(4)])
    c = only("S13", weight=25)
    assert not violations(p, c, {"s0": ("MON", 1), "s1": ("MON", 2), "s2": ("TUE", 1), "s3": ("TUE", 2)})
    assert violations(p, c, {"s0": ("MON", 1), "s1": ("MON", 2), "s2": ("MON", 4), "s3": ("TUE", 1)})[0].penalty == 50
    assert not violations(p, c, {})


def test_s14_minimal_perturbation() -> None:
    p, c = problem([session("a")]), only("S14", weight=500, w_room=50)
    reference = {"a": Placement("MON", 1, "R1")}
    assert not violations(p, c, {"a": ("MON", 1, "R1")}, reference=reference)
    assert violations(p, c, {"a": ("MON", 1, "R2")}, reference=reference)[0].penalty == 50
    assert sum(v.penalty for v in violations(p, c, {"a": ("TUE", 1, "R2")}, reference=reference)) == 550
    assert not violations(p, c, {"a": ("TUE", 1)})  # no reference


def test_s15_teacher_consecutive() -> None:
    p = problem([session(f"s{i}", promos=(f"P{i}",)) for i in range(4)])
    c = only("S15", weight=100, max_consecutive=3)
    assert not violations(p, c, {f"s{i}": ("MON", i + 1) for i in range(3)})
    assert violations(p, c, {f"s{i}": ("MON", i + 1) for i in range(4)})[0].penalty == 100
    assert not violations(p, c, {"s0": ("MON", 1), "s1": ("MON", 2), "s2": ("MON", 3), "s3": ("MON", 5)})


# --------------------------------------------------------------------------- registry
def test_registry_and_catalog() -> None:
    codes = list(registry())
    assert codes == [f"H{i:02d}" for i in range(1, 17)] + [f"S{i:02d}" for i in range(1, 17)]
    assert [entry["code"] for entry in catalog()] == codes
    assert all(entry["name_fr"] and entry["description_fr"] for entry in catalog())


def test_constraint_set_modes_and_overrides() -> None:
    default = ConstraintSet()
    assert default.get("H16") is None and default.get("H13").mode == "SOFT"
    assert only("H02", "SOFT").get("H02").mode == "HARD"  # mode not allowed: falls back


def test_parse_time_accepts_the_usual_spellings() -> None:
    assert {parse_time(v) for v in ("8H", "08:00", "8h00", "8")} == {480}
    for bad in ("25:00", "midi"):
        with pytest.raises(ValueError):
            parse_time(bad)
