"""Fast, explainable feasibility checks run before solving."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.domain.constraints.base import HARD, BaseConstraint
from app.domain.constraints.registry import ConstraintSet
from app.domain.problem import Placement, Problem
from app.domain.state import State


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # ERROR | WARNING
    message_fr: str
    entities: tuple[tuple[str, str, str], ...] = field(default=())
    actions_fr: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message_fr": self.message_fr,
            "entities": [{"type": t, "id": i, "label": label} for t, i, label in self.entities],
            "actions_fr": list(self.actions_fr),
        }


def allowed_starts(problem: Problem, constraints: ConstraintSet, sid: str) -> list[tuple[str, int]]:
    """Start positions surviving the domain rules (H07, H10, H11) and room availability."""
    state = State(problem)
    out = []
    filters: list[Callable[[str, int], bool]] = []
    for code in ("H07", "H10", "H11"):
        c = constraints.get(code)
        if c and c.mode == HARD:
            def has_violation(day: str, slot: int, c: BaseConstraint = c) -> bool:
                state.assignments[sid] = Placement(day, slot)
                try:
                    return bool(c.evaluate(state, sid))
                finally:
                    del state.assignments[sid]

            filters.append(has_violation)
    s = problem.sessions[sid]
    rooms = [problem.rooms[r] for r in problem.room_domain[sid]]
    for day, slot in problem.all_starts(sid):
        if any(f(day, slot) for f in filters):
            continue
        start, end = problem.grids[s.grid_code].interval(slot, s.duration)
        if any(r.available(day, start, end) for r in rooms):
            out.append((day, slot))
    return out


def run_prechecks(problem: Problem, constraints: ConstraintSet) -> list[Finding]:
    findings: list[Finding] = []
    starts = {sid: allowed_starts(problem, constraints, sid) for sid in problem.sessions}

    # 1. Empty domains
    for sid in problem.sessions:
        entity = (("session", sid, problem.describe(sid)),)
        if not problem.room_domain[sid]:
            findings.append(Finding(
                "H06", "ERROR", f"Séance impossible : aucune salle compatible pour {problem.describe(sid)}.", entity,
                ("Ajouter un type de salle accepté", "Vérifier l'effectif et la capacité des salles")))
        elif not starts[sid]:
            findings.append(Finding(
                "H07", "ERROR", f"Séance impossible : aucun créneau pour {problem.describe(sid)}.", entity,
                ("Alléger les indisponibilités de l'enseignant", "Vérifier les créneaux interdits")))

    # 2. Teacher load
    for tid, sids in problem.sessions_of_teacher.items():
        load = sum(problem.sessions[s].duration for s in sids)
        available = len({(d, k + i) for s in sids for d, k in starts[s] for i in range(problem.sessions[s].duration)})
        if load > available:
            name = problem.teachers[tid].name
            findings.append(Finding(
                "H02", "ERROR", f"{name} doit assurer {load} créneaux mais n'est disponible que sur {available}.",
                (("teacher", tid, name),), ("Réduire les indisponibilités", "Confier des séances à un autre enseignant")))

    # 3. Daily load of each group
    h08 = constraints.get("H08")
    loads: dict[str, int] = {}
    for _cid, cohort in problem.cohorts.items():
        load = sum(problem.sessions[s].duration for s in cohort.session_ids)
        loads[cohort.promotion_id] = max(loads.get(cohort.promotion_id, 0), load)
        promo = problem.promotions[cohort.promotion_id]
        slots = len(problem.grids[promo.grid_code].slots)
        per_day = slots
        if h08 and h08.mode == HARD:
            per_day = min(slots, promo.max_slots_per_day or h08.params.max_slots_per_day)
        capacity = per_day * len(problem.days)
        if load > capacity:
            findings.append(Finding(
                "H08", "ERROR", f"{cohort.label} a {load} créneaux à placer pour {capacity} possibles par semaine.",
                (("promotion", promo.id, promo.code),), ("Augmenter le maximum de créneaux par jour",)))

    # 4. Pathway bound (H13)
    h13 = constraints.get("H13")
    if h13 and h13.params.scope == "all_sessions":
        for source, target in problem.links:
            a, b = problem.promotions[source], problem.promotions[target]
            available = len(problem.grids[a.grid_code].slots) * len(problem.days)
            shared = sum(problem.sessions[s].duration for s in problem.sessions_of_promotion.get(source, ())
                         if target in problem.sessions[s].promotion_ids)
            need = loads.get(source, 0) + loads.get(target, 0) - shared
            if need <= available:
                continue
            entities = (("link", f"{source}>{target}", f"{a.code}→{b.code}"),)
            if h13.mode == HARD:
                findings.append(Finding(
                    "H13", "ERROR",
                    f"Impossible : {a.code} et {b.code} (lien de parcours, mode dur) demandent {need} créneaux "
                    f"distincts pour {available} disponibles.",
                    entities,
                    ("Passer H13 en souple", "Limiter H13 aux modules avec redoublants",
                     "Autoriser davantage de créneaux (samedi après-midi)")))
            else:
                findings.append(Finding(
                    "H13", "WARNING",
                    f"{a.code} et {b.code} demandent {need} créneaux pour {available} : au moins "
                    f"{need - available} chevauchement(s) sont inévitables.", entities))

    # 5. Room capacity per compatible room set
    demand_sets = {frozenset(problem.room_domain[s]) for s in problem.sessions if problem.room_domain[s]}
    for rooms in sorted(demand_sets, key=len):
        members = [s for s in problem.sessions if problem.room_domain[s] and set(problem.room_domain[s]) <= rooms]
        need = sum(problem.sessions[s].duration for s in members)
        reference_grid = problem.grids[problem.sessions[members[0]].grid_code]
        supply = sum(problem.rooms[r].available(day, slot.start, slot.end)
                     for r in rooms for day in problem.days for slot in reference_grid.slots)
        if need > supply:
            names = ", ".join(sorted(problem.rooms[r].name for r in rooms)[:5])
            findings.append(Finding(
                "H04", "ERROR",
                f"{len(members)} séances demandent {need} créneaux-salles, mais seuls {supply} sont libres ({names}…).",
                (), ("Accepter d'autres types de salle", "Vérifier les réservations du pôle")))
    return findings
