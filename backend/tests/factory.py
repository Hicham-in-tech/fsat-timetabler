"""Tiny hand-made and random problem instances for domain and solver tests."""

import random
from typing import Any

from app.domain.constraints.registry import ConstraintSet, Setting, registry
from app.domain.problem import (
    GroupInfo,
    Placement,
    Problem,
    PromotionInfo,
    RoomInfo,
    SessionInfo,
    TeacherInfo,
)
from app.domain.time_grid import Grid, Slot
from app.domain.validator import IncrementalValidator

H = 60
LICENCE = Grid("LICENCE", (
    Slot(1, 8 * H, 9 * H + 45, "AM"),
    Slot(2, 10 * H, 11 * H + 45, "AM"),
    Slot(3, 12 * H, 13 * H + 45, "AM", True),
    Slot(4, 14 * H, 15 * H + 45, "PM"),
    Slot(5, 16 * H, 17 * H + 45, "PM"),
))
MASTER = Grid("MASTER", (
    Slot(1, 8 * H + 30, 10 * H + 15, "AM"),
    Slot(2, 10 * H + 30, 12 * H + 15, "AM"),
    Slot(3, 14 * H + 30, 16 * H + 15, "PM"),
    Slot(4, 16 * H + 30, 18 * H + 15, "PM"),
))


def room(rid: str, capacity: int = 100, type_code: str = "TD", **extra: Any) -> RoomInfo:
    return RoomInfo(id=rid, code=rid, name=f"Salle {rid}", type_code=type_code, capacity=capacity, **extra)


def teacher(tid: str, **extra: Any) -> TeacherInfo:
    return TeacherInfo(id=tid, code=tid, name=f"Pr. {tid}", **extra)


def promotion(pid: str, semester: int = 3, grid: str = "LICENCE", headcount: int = 40, **extra: Any) -> PromotionInfo:
    return PromotionInfo(id=pid, code=pid, name=pid, semester=semester, headcount=headcount, grid_code=grid, **extra)


def session(sid: str, teachers: tuple[str, ...] = ("T1",), promos: tuple[str, ...] = ("P1",),
            groups: tuple[str, ...] = (), kind: str = "CM", module: str = "", duration: int = 1,
            grid: str = "LICENCE", headcount: int = 30, **extra: Any) -> SessionInfo:
    module = module or f"M-{sid}"
    audience = groups or tuple(f"{p}-{g}" for p in promos for g in ("G1", "G2"))
    return SessionInfo(
        id=sid, module_id=module, module_code=module, module_name=module, kind=kind, duration=duration,
        grid_code=grid, audience=frozenset(audience), audience_label="+".join(promos),
        promotion_ids=promos, teacher_ids=teachers, headcount=headcount, **extra)


def problem(sessions: list[SessionInfo], rooms: list[RoomInfo] | None = None,
            teachers: list[TeacherInfo] | None = None, promotions: list[PromotionInfo] | None = None,
            links: tuple[tuple[str, str], ...] = (), **extra: Any) -> Problem:
    rooms = rooms if rooms is not None else [room("R1"), room("R2"), room("R3")]
    pids = sorted({p for s in sessions for p in s.promotion_ids} | {p for link in links for p in link})
    promotions = promotions or [promotion(p) for p in pids]
    known = {t.id for t in teachers or []}
    teachers = [*(teachers or []), *(teacher(t) for t in sorted({t for s in sessions for t in s.teacher_ids} - known))]
    groups = {g: GroupInfo(g, g.split("-")[1], g.split("-")[0]) for s in sessions for g in s.audience}
    return Problem(
        grids={"LICENCE": LICENCE, "MASTER": MASTER},
        promotions={p.id: p for p in promotions},
        groups=groups,
        rooms={r.id: r for r in rooms},
        teachers={t.id: t for t in teachers},
        sessions={s.id: s for s in sessions},
        links=links,
        **extra,
    )


def only(code: str, mode: str | None = None, weight: int | None = None, **params: Any) -> ConstraintSet:
    """A profile with a single active rule."""
    return selected({code: (mode, weight, params)})


def selected(rules: dict[str, tuple[str | None, int | None, dict[str, Any]]]) -> ConstraintSet:
    settings = {}
    for code, cls in registry().items():
        if code in rules:
            mode, weight, params = rules[code]
            settings[code] = Setting(True, mode or cls.default_mode,
                                     cls.default_weight if weight is None else weight, params)
        else:
            settings[code] = Setting(False, cls.default_mode, 0)
    return ConstraintSet(settings)


def violations(p: Problem, constraints: ConstraintSet, placed: dict[str, tuple[Any, ...]], **extra: Any) -> list[Any]:
    assignments = {sid: Placement(*value) for sid, value in placed.items()}
    return list(IncrementalValidator(p, constraints, assignments, **extra).report().violations)


def random_problem(seed: int) -> Problem:
    """Two linked Licence promotions and one Master promotion sharing teachers and rooms."""
    rng = random.Random(seed)
    promos = [promotion("P1", semester=1), promotion("P2", semester=3), promotion("M1", semester=1, grid="MASTER")]
    teachers = [f"T{i}" for i in range(1, 5)]
    sessions = []
    for i in range(14):
        promo = rng.choice(promos)
        kind = rng.choice(["CM", "CM", "TD", "TP"])
        groups = (f"{promo.id}-{rng.choice(['G1', 'G2'])}",) if kind != "CM" else ()
        promos_of = (promo.id,)
        if kind == "CM" and promo.id != "M1" and rng.random() < 0.3:
            promos_of = ("P1", "P2")  # shared lecture between linked promotions
        sessions.append(session(
            f"s{i}", teachers=tuple(rng.sample(teachers, 2 if rng.random() < 0.15 else 1)), promos=promos_of,
            groups=groups, kind=kind,
            module=f"{promo.id}-mod{rng.randint(1, 3)}", duration=2 if kind == "TP" and rng.random() < 0.5 else 1,
            grid=promo.grid_code))
    return problem(sessions, rooms=[room("R1", 120), room("R2", 40), room("R3", 40), room("R4", 30)],
                   teachers=[teacher(t, priority=rng.randint(1, 3)) for t in teachers],
                   promotions=promos, links=(("P1", "P2"),))


def random_times(p: Problem, seed: int) -> dict[str, Placement]:
    rng = random.Random(seed)
    out = {}
    for sid in p.sessions:
        day, slot = rng.choice(p.all_starts(sid))
        out[sid] = Placement(day, slot)
    return out
