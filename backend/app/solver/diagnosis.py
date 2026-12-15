"""Explain infeasibility: pre-checks first, then a minimal core from CP-SAT assumptions."""

from collections.abc import Hashable
from typing import cast

from ortools.sat.python import cp_model

from app.domain.constraints.base import HARD
from app.domain.constraints.registry import ConstraintSet
from app.domain.problem import Placement, Problem
from app.solver.context import ModelContext
from app.solver.prechecks import Finding, run_prechecks

ACTIONS = {
    "H07": ("Alléger les indisponibilités de cet enseignant",),
    "H08": ("Augmenter le maximum de créneaux par jour", "Passer H08 en souple"),
    "H09": ("Autoriser plus de créneaux consécutifs", "Passer H09 en souple"),
    "H11": ("Débloquer des créneaux",),
    "H12": ("Déverrouiller la séance",),
    "H13": ("Passer H13 en souple", "Limiter H13 aux modules avec redoublants", "Autoriser le samedi après-midi"),
    "H16": ("Désactiver l'ordre CM avant TD",),
    "ROOM_CAPACITY": ("Accepter d'autres types de salle", "Vérifier les réservations du pôle"),
    "H04_EXTERNAL": ("Vérifier les réservations du pôle",),
}


def _describe(problem: Problem, key: tuple[str, ...]) -> tuple[str, str]:
    code = key[0]
    if code == "H07":
        return "H07", f"indisponibilités de {problem.teachers[key[1]].name}"
    if code in ("H08", "H09"):
        label = "charge journalière" if code == "H08" else "pause obligatoire"
        return code, f"{label} de {problem.promotions[key[1]].code}"
    if code == "H12":
        return code, f"verrouillage de {problem.describe(key[1])}"
    if code == "H13":
        return code, f"non-chevauchement {problem.promotions[key[1]].code} → {problem.promotions[key[2]].code}"
    if code == "H16":
        return code, "ordre CM avant TD"
    if code == "ROOM_CAPACITY":
        return "H04", "nombre de salles compatibles"
    if code == "H04_EXTERNAL":
        return "H04", "réservations des autres établissements"
    return code, {"H10": "séances longues contiguës", "H11": "créneaux interdits"}.get(code, code)


def diagnose(
    problem: Problem,
    constraints: ConstraintSet,
    locked: dict[str, Placement] | None = None,
    time_limit: float = 30,
) -> list[Finding]:
    """Return the findings explaining why no timetable exists (empty if none could be proven)."""
    errors = [f for f in run_prechecks(problem, constraints) if f.severity == "ERROR"]
    if errors:
        return errors

    ctx = ModelContext(problem, constraints, locked, diagnose=True)
    for constraint in constraints:
        if constraint.mode == HARD:
            constraint.post(ctx)
    keys: dict[int, Hashable] = {literal.index: key for key, literal in ctx.assumptions.items()}

    def infeasible(active: list[Hashable]) -> tuple[bool, list[Hashable]]:
        model = ctx.model.clone()
        model.clear_assumptions()
        model.add_assumptions([model.get_bool_var_from_proto_index(ctx.assumptions[k].index) for k in active])
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(1.0, time_limit / 4)
        solver.parameters.num_workers = 1
        if solver.solve(model) != cp_model.INFEASIBLE:
            return False, []
        return True, [keys[i] for i in solver.sufficient_assumptions_for_infeasibility() if i in keys]

    failed, core = infeasible(list(ctx.assumptions))
    if not failed:
        return []
    # Deletion filter: drop every family the infeasibility does not need.
    for key in list(core):
        if key not in core:
            continue
        rest = [k for k in core if k != key]
        still, smaller = infeasible(rest)
        if still:
            core = smaller or rest

    described = [(key, *_describe(problem, key)) for key in cast(list[tuple[str, ...]], core)]
    if not described:
        return [Finding("H01", "ERROR", "Impossible même sans les règles assouplissables : vérifiez les effectifs, "
                        "les salles et la charge des enseignants.")]
    summary = " + ".join(label for _, _, label in described)
    actions = tuple(dict.fromkeys(a for key, _, _ in described for a in ACTIONS.get(str(key[0]), ())))
    entities = tuple(("constraint", ":".join(map(str, key)), f"{code} — {label}") for key, code, label in described)
    return [Finding(described[0][1], "ERROR", f"Impossible : ces règles se contredisent — {summary}.", entities, actions)]
