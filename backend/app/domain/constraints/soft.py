"""Soft constraints S01–S16. Each ``evaluate`` and ``post`` pair computes the same penalty."""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.constraints.base import SOFT, BaseConstraint, Violation
from app.domain.constraints.registry import register_constraint
from app.domain.constraints.util import consecutive_windows, day_slots, runs_of
from app.domain.problem import Placement, Problem
from app.domain.state import State
from app.domain.time_grid import DAY_FR, Slot

if TYPE_CHECKING:
    from app.solver.context import ModelContext, RoomContext

PRIORITY_MULTIPLIER = {1: 1, 2: 2, 3: 4, 4: 8, 5: 16}


class _Params(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Soft(BaseConstraint):
    allowed_modes = (SOFT,)
    default_mode = SOFT


class _PerSession(_Soft):
    """Penalty depending only on where one session starts."""

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        raise NotImplementedError

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield ("s", sid)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        sid = key[1]
        p = state.assignments.get(sid)
        if not p:
            return []
        penalty, message = self.units(state.problem, sid, p.day, p.slot)
        if not penalty:
            return []
        return [Violation(self.code, SOFT, penalty, message, (sid,))]

    def post(self, ctx: ModelContext) -> None:
        for sid, variables in ctx.starts.items():
            for (day, slot), var in variables.items():
                penalty, _ = self.units(ctx.problem, sid, day, slot)
                ctx.penalize(self.code, var, penalty)


def _covered(problem: Problem, sid: str, slot: int) -> tuple[Slot, ...]:
    return problem.grid_of(sid).span(slot, problem.sessions[sid].duration)


@register_constraint
class S01Midday(_PerSession):
    code = "S01"
    name_fr = "Éviter le créneau 12h–14h"
    description_fr = "Le créneau de midi reste exceptionnel."
    default_weight = 300

    class Params(_Params):
        max_midday_per_week: int = Field(1, ge=0, title="Utilisations tolérées par promotion et par semaine")
        w_excess: int = Field(2000, ge=0, title="Pénalité par usage excédentaire")

    def _is_midday(self, problem: Problem, sid: str, slot: int) -> bool:
        return any(s.is_midday for s in _covered(problem, sid, slot))

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        if not self._is_midday(problem, sid, slot):
            return 0, ""
        return self.weight, f"{problem.describe(sid)} utilise le créneau de midi le {DAY_FR[day]}."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield ("s", sid)
        for pid in state.problem.sessions[sid].promotion_ids:
            yield ("p", pid)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        if key[0] == "s":
            return super().evaluate(state, key)
        sids = [s for s in state.problem.sessions_of_promotion.get(key[1], ())
                if s in state.assignments and self._is_midday(state.problem, s, state.assignments[s].slot)]
        excess = len(sids) - self.params.max_midday_per_week
        if excess <= 0:
            return []
        promo = state.problem.promotions[key[1]]
        return [Violation(
            self.code, SOFT, excess * self.params.w_excess,
            f"{promo.code} utilise le créneau de midi {len(sids)} fois (toléré : {self.params.max_midday_per_week}).",
            tuple(sids), (("promotion", promo.id, promo.code),))]

    def post(self, ctx: ModelContext) -> None:
        super().post(ctx)
        for _pid, sids in ctx.problem.sessions_of_promotion.items():
            literals = [var for sid in sids for (_, slot), var in ctx.starts[sid].items()
                        if self._is_midday(ctx.problem, sid, slot)]
            if literals:
                excess = ctx.excess(sum(literals), self.params.max_midday_per_week, len(literals))
                ctx.penalize(self.code, excess, self.params.w_excess)


def _saturday(problem: Problem, sid: str, day: str, slot: int, half: str) -> bool:
    if day != "SAT":
        return False
    afternoon = any(s.half_day == "PM" for s in _covered(problem, sid, slot))
    return afternoon == (half == "PM")


@register_constraint
class S02SaturdayMorning(_PerSession):
    code = "S02"
    name_fr = "Samedi matin"
    description_fr = "Limiter les séances du samedi matin."
    default_weight = 150

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        if not _saturday(problem, sid, day, slot, "AM"):
            return 0, ""
        return self.weight, f"{problem.describe(sid)} a lieu le samedi matin."


@register_constraint
class S03SaturdayAfternoon(_PerSession):
    code = "S03"
    name_fr = "Samedi après-midi"
    description_fr = "Très pénalisé par défaut ; l'interdiction se règle avec la contrainte H11."
    default_weight = 3000

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        if not _saturday(problem, sid, day, slot, "PM"):
            return 0, ""
        return self.weight, f"{problem.describe(sid)} a lieu le samedi après-midi."


def _teacher_grid(problem: Problem, teacher_id: str) -> str:
    codes = [problem.sessions[s].grid_code for s in problem.sessions_of_teacher[teacher_id]]
    return max(sorted(set(codes)), key=codes.count)


def _gap_slots(problem: Problem, grid_code: str, occupied: set[int]) -> int:
    """Empty slots between the first and last occupied ones; an empty midday slot is a break, not a gap."""
    if len(occupied) < 2:
        return 0
    grid = problem.grids[grid_code]
    return sum(1 for s in grid.slots
               if min(occupied) < s.index < max(occupied) and s.index not in occupied and not s.is_midday)


def _post_gaps(ctx: ModelContext, busy: dict[int, Any], grid_code: str) -> list[Any]:
    """One literal per non-midday slot that is empty while both sides of the day are used."""
    grid = ctx.problem.grids[grid_code]
    gaps = []
    for slot in grid.slots:
        if slot.is_midday:
            continue
        before = [v for k, v in busy.items() if k < slot.index and not isinstance(v, int)]
        after = [v for k, v in busy.items() if k > slot.index and not isinstance(v, int)]
        if not before or not after:
            continue
        gap = ctx.model.new_bool_var("")
        clause = [ctx.any_of(before).Not(), ctx.any_of(after).Not(), gap]
        if not isinstance(busy[slot.index], int):
            clause.append(busy[slot.index])
        ctx.model.add_bool_or(clause)
        gaps.append(gap)
    return gaps


@register_constraint
class S04TeacherModuleClustering(_Soft):
    code = "S04"
    name_fr = "Regroupement d'un module chez un enseignant"
    description_fr = "Les séances d'un même module d'un enseignant sont le même jour et consécutives."
    default_weight = 200  # per extra day

    class Params(_Params):
        w_gap: int = Field(80, ge=0, title="Pénalité par trou entre deux séances")
        w_extra_day: int = Field(500, ge=0, title="Pénalité par jour au-delà du maximum")
        max_days_per_teacher_module: int = Field(2, ge=1, title="Jours maximum par module")
        max_per_day: int = Field(4, ge=1, title="Créneaux maximum par jour pour un module")

    def _sessions(self, problem: Problem, teacher_id: str, module_id: str) -> list[str]:
        return [s for s in problem.sessions_of_teacher.get(teacher_id, ())
                if problem.sessions[s].module_id == module_id]

    def _minimum_days(self, problem: Problem, sids: list[str]) -> int:
        total = sum(problem.sessions[s].duration for s in sids)
        return max(1, int(-(-total // self.params.max_per_day)))

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        s = state.problem.sessions[sid]
        for tid in s.teacher_ids:
            yield (tid, s.module_id)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        teacher_id, module_id = key
        problem = state.problem
        sids = [s for s in self._sessions(problem, teacher_id, module_id) if s in state.assignments]
        if len(sids) < 2:
            return []
        grid_code = _teacher_grid(problem, teacher_id)
        days: dict[str, list[str]] = {}
        for sid in sids:
            days.setdefault(state.assignments[sid].day, []).append(sid)
        extra = max(0, len(days) - self._minimum_days(problem, self._sessions(problem, teacher_id, module_id)))
        over = max(0, len(days) - self.params.max_days_per_teacher_module)
        gaps = sum(_gap_slots(problem, grid_code, set(state.occupied_slots(v, grid_code))) for v in days.values())
        penalty = extra * self.weight + over * self.params.w_extra_day + gaps * self.params.w_gap
        if not penalty:
            return []
        teacher = problem.teachers[teacher_id]
        module = problem.sessions[sids[0]].module_name
        listed = " et ".join(DAY_FR[d] for d in problem.days if d in days)
        detail = f"sur {len(days)} jours ({listed})" if extra else f"avec {gaps} trou(s) le {listed}"
        return [Violation(self.code, SOFT, penalty, f"{teacher.name} donne {module} {detail}.",
                          tuple(sids), (("teacher", teacher_id, teacher.name),),
                          "Regrouper ces séances le même jour, l'une après l'autre.")]

    def post(self, ctx: ModelContext) -> None:
        problem = ctx.problem
        for teacher_id, all_sids in problem.sessions_of_teacher.items():
            modules: dict[str, list[str]] = {}
            for sid in all_sids:
                modules.setdefault(problem.sessions[sid].module_id, []).append(sid)
            grid_code = ctx.teacher_grid[teacher_id]
            grid = problem.grids[grid_code]
            for sids in modules.values():
                if len(sids) < 2:
                    continue
                used_days = []
                for day in problem.days:
                    literals = [v for sid in sids for (d, _), v in ctx.starts[sid].items() if d == day]
                    used = ctx.any_of(literals)
                    if isinstance(used, int):
                        continue
                    used_days.append(used)
                    busy = {
                        s.index: ctx.any_of([v for sid in sids for v in ctx.slot_starts(sid, day, grid_code, s.index)])
                        for s in grid.slots
                    }
                    for gap in _post_gaps(ctx, busy, grid_code):
                        ctx.penalize(self.code, gap, self.params.w_gap)
                minimum = self._minimum_days(problem, sids)
                total = sum(used_days)
                ctx.penalize(self.code, ctx.excess(total, minimum, len(used_days)), self.weight)
                ctx.penalize(self.code, ctx.excess(total, self.params.max_days_per_teacher_module, len(used_days)),
                             self.params.w_extra_day)


@register_constraint
class S05TeacherCompactness(_Soft):
    code = "S05"
    name_fr = "Compacité de l'enseignant"
    description_fr = "Minimiser les jours de présence et les trous dans la journée."
    default_weight = 60  # per day present

    class Params(_Params):
        w_gap: int = Field(20, ge=0, title="Pénalité par créneau vide")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for tid in state.problem.sessions[sid].teacher_ids:
                yield (tid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        sids = sorted(state.by_teacher.get(key, ()))
        if not sids:
            return []
        teacher = state.problem.teachers[key[0]]
        grid_code = _teacher_grid(state.problem, key[0])
        gaps = _gap_slots(state.problem, grid_code, set(state.occupied_slots(sids, grid_code)))
        suffix = f" avec {gaps} trou(s)" if gaps else ""
        return [Violation(self.code, SOFT, self.weight + gaps * self.params.w_gap,
                          f"{teacher.name} est présent le {DAY_FR[key[1]]}{suffix}.",
                          tuple(sids), (("teacher", teacher.id, teacher.name),))]

    def post(self, ctx: ModelContext) -> None:
        for teacher_id in ctx.problem.sessions_of_teacher:
            grid_code = ctx.teacher_grid[teacher_id]
            for day in ctx.problem.days:
                busy = {s.index: ctx.teacher_busy(teacher_id, day, s.index)
                        for s in ctx.problem.grids[grid_code].slots}
                literals = [v for v in busy.values() if not isinstance(v, int)]
                if not literals:
                    continue
                ctx.penalize(self.code, ctx.any_of(literals), self.weight)
                for gap in _post_gaps(ctx, busy, grid_code):
                    ctx.penalize(self.code, gap, self.params.w_gap)


@register_constraint
class S06TeacherPreferences(_PerSession):
    code = "S06"
    name_fr = "Préférences des enseignants"
    description_fr = "Jours et créneaux souhaités, pondérés par la priorité (ancienneté)."
    default_weight = 40

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        s = problem.sessions[sid]
        covered = {x.index for x in _covered(problem, sid, slot)}
        total, names = 0, []
        for tid in s.teacher_ids:
            teacher = problem.teachers[tid]
            prefs = [p for p in teacher.preferences if not p.strict]
            days = {p.day for p in prefs if p.kind == "PREFERRED_DAY"}
            slots = {p.slot_index for p in prefs if p.kind == "PREFERRED_SLOT"}
            broken = [p for p in prefs if
                      (p.kind == "AVOID_DAY" and p.day == day)
                      or (p.kind == "AVOID_SLOT" and p.slot_index in covered and p.day in (None, day))
                      or (p.kind == "PREFERRED_DAY" and day not in days)
                      or (p.kind == "PREFERRED_SLOT" and not covered & slots)]
            if not broken:
                continue
            base = max((p.weight_override for p in broken if p.weight_override is not None), default=self.weight)
            total += base * PRIORITY_MULTIPLIER.get(teacher.priority, 1)
            names.append(teacher.name)
        return total, f"{problem.describe(sid)} est placée hors des préférences de {', '.join(names)}."


class _PerCohortDay(_Soft):
    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for cid in state.problem.cohorts_of[sid]:
                yield (cid, placement.day)

    def _violation(self, state: State, cohort_id: str, sids: Iterable[str], penalty: int, message: str) -> Violation:
        cohort = state.problem.cohorts[cohort_id]
        return Violation(self.code, SOFT, penalty, message, tuple(sorted(sids)),
                         (("promotion", cohort.promotion_id, cohort.label),))


@register_constraint
class S07CohortGaps(_PerCohortDay):
    code = "S07"
    name_fr = "Trous dans la journée d'une promotion"
    description_fr = "Éviter les créneaux vides encadrés par deux séances."
    default_weight = 50

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        occupied = day_slots(state, *key)
        cohort = state.problem.cohorts[key[0]]
        grid_code = state.problem.promotions[cohort.promotion_id].grid_code
        gaps = _gap_slots(state.problem, grid_code, set(occupied))
        if not gaps:
            return []
        return [self._violation(state, key[0], {s for v in occupied.values() for s in v}, gaps * self.weight,
                                f"{cohort.label} a {gaps} trou(s) le {DAY_FR[key[1]]}.")]

    def post(self, ctx: ModelContext) -> None:
        for cid in ctx.problem.cohorts:
            grid_code = ctx.cohort_grid(cid)
            for day in ctx.problem.days:
                busy = {s.index: ctx.cohort_busy(cid, day, s.index) for s in ctx.problem.grids[grid_code].slots}
                for gap in _post_gaps(ctx, busy, grid_code):
                    ctx.penalize(self.code, gap, self.weight)


@register_constraint
class S08IsolatedHalfDay(_PerCohortDay):
    code = "S08"
    name_fr = "Pas de séance isolée dans une demi-journée"
    description_fr = "Un étudiant ne vient pas pour une seule séance courte."
    default_weight = 40

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        occupied = day_slots(state, *key)
        cohort = state.problem.cohorts[key[0]]
        grid = state.problem.grids[state.problem.promotions[cohort.promotion_id].grid_code]
        out = []
        for half, label in (("AM", "matin"), ("PM", "après-midi")):
            used = [s.index for s in grid.slots if s.half_day == half and s.index in occupied]
            if len(used) == 1:
                out.append(self._violation(state, key[0], occupied[used[0]], self.weight,
                                           f"{cohort.label} n'a qu'une séance le {DAY_FR[key[1]]} {label}."))
        return out

    def post(self, ctx: ModelContext) -> None:
        for cid in ctx.problem.cohorts:
            grid = ctx.problem.grids[ctx.cohort_grid(cid)]
            for day in ctx.problem.days:
                for half in ("AM", "PM"):
                    busy = [ctx.cohort_busy(cid, day, s.index) for s in grid.slots if s.half_day == half]
                    literals = [v for v in busy if not isinstance(v, int)]
                    if not literals:
                        continue
                    lone = ctx.model.new_bool_var("")
                    # exactly one occupied slot  =>  lone
                    for i, v in enumerate(literals):
                        others = [o for j, o in enumerate(literals) if j != i]
                        ctx.model.add_bool_or([v.Not(), lone, *others])
                    ctx.penalize(self.code, lone, self.weight)


@register_constraint
class S09CmTdChained(_Soft):
    code = "S09"
    name_fr = "CM et TD enchaînés"
    description_fr = "Le TD d'un module suit (ou précède) immédiatement son CM le même jour."
    default_weight = 30

    def _cms(self, problem: Problem, td: str) -> list[str]:
        s = problem.sessions[td]
        sids = problem.sessions_of_module.get(s.module_id, ())
        return [c for c in sids if problem.sessions[c].kind == "CM"
                and problem.sessions[c].audience & s.audience and problem.sessions[c].grid_code == s.grid_code]

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        s = state.problem.sessions[sid]
        yield from (s.module_ids or (s.module_id,))

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        problem = state.problem
        out = []
        for td in problem.sessions_of_module.get(key, ()):
            if problem.sessions[td].kind != "TD" or problem.sessions[td].module_id != key or td not in state.assignments:
                continue
            cms = [c for c in self._cms(problem, td) if c in state.assignments]
            if not cms or any(self._adjacent(state, c, td) for c in cms):
                continue
            out.append(Violation(self.code, SOFT, self.weight,
                                 f"{problem.describe(td)} n'est pas enchaîné avec son cours magistral.",
                                 (td, *cms)))
        return out

    def _adjacent(self, state: State, a: str, b: str) -> bool:
        pa, pb = state.assignments[a], state.assignments[b]
        first, second = (a, b) if pa.slot <= pb.slot else (b, a)
        start = state.assignments[first].slot + state.problem.sessions[first].duration
        return pa.day == pb.day and state.assignments[second].slot == start

    def post(self, ctx: ModelContext) -> None:
        problem = ctx.problem
        for td, s in problem.sessions.items():
            if s.kind != "TD":
                continue
            cms = self._cms(problem, td)
            if not cms:
                continue
            chained = []
            for (day, slot), var in ctx.starts[td].items():
                for cm in cms:
                    for k in (slot + s.duration, slot - problem.sessions[cm].duration):
                        other = ctx.starts[cm].get((day, k))
                        if other is not None:
                            both = ctx.model.new_bool_var("")
                            ctx.model.add_implication(both, var)
                            ctx.model.add_implication(both, other)
                            chained.append(both)
            lone = ctx.model.new_bool_var("")
            ctx.model.add_bool_or([lone, *chained])
            ctx.penalize(self.code, lone, self.weight)


@register_constraint
class S10ModuleSpread(_PerCohortDay):
    code = "S10"
    name_fr = "Répartition hebdomadaire d'un module"
    description_fr = "Limiter les séances d'un même module le même jour."
    default_weight = 100

    class Params(_Params):
        max_sessions_per_module_per_day: int = Field(2, ge=1, title="Séances d'un module par jour")

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        limit = self.params.max_sessions_per_module_per_day
        modules: dict[str, list[str]] = {}
        for sid in sorted(state.by_cohort.get(key, ())):
            modules.setdefault(state.problem.sessions[sid].module_name, []).append(sid)
        cohort = state.problem.cohorts[key[0]]
        return [
            self._violation(state, key[0], sids, (len(sids) - limit) * self.weight,
                            f"{cohort.label} a {len(sids)} séances de {name} le {DAY_FR[key[1]]}.")
            for name, sids in modules.items() if len(sids) > limit
        ]

    def post(self, ctx: ModelContext) -> None:
        limit = self.params.max_sessions_per_module_per_day
        for _cid, cohort in ctx.problem.cohorts.items():
            modules: dict[str, list[str]] = {}
            for sid in cohort.session_ids:
                modules.setdefault(ctx.problem.sessions[sid].module_name, []).append(sid)
            for sids in modules.values():
                if len(sids) <= limit:
                    continue
                for day in ctx.problem.days:
                    literals = [v for sid in sids for (d, _), v in ctx.starts[sid].items() if d == day]
                    ctx.penalize(self.code, ctx.excess(sum(literals), limit, len(sids)), self.weight)


@register_constraint
class S11RoomStability(_Soft):
    code = "S11"
    name_fr = "Stabilité des salles"
    description_fr = "Peu de salles différentes par promotion et par module."
    default_weight = 15  # per distinct room above the threshold
    family = "room"

    class Params(_Params):
        max_rooms_per_promotion: int = Field(3, ge=1, title="Salles distinctes tolérées par promotion")
        w_module: int = Field(10, ge=0, title="Pénalité par salle supplémentaire pour un module")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        s = state.problem.sessions[sid]
        for pid in s.promotion_ids:
            yield ("p", pid)
        yield ("m", s.module_id)

    def _members(self, problem: Problem, key: tuple[str, str]) -> list[str]:
        if key[0] == "p":
            return list(problem.sessions_of_promotion.get(key[1], ()))
        return [s for s in problem.sessions_of_module.get(key[1], ()) if problem.sessions[s].module_id == key[1]]

    def _free(self, key: tuple[str, str]) -> tuple[int, int]:
        return (self.params.max_rooms_per_promotion, self.weight) if key[0] == "p" else (1, self.params.w_module)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        sids = [s for s in self._members(state.problem, key)
                if s in state.assignments and state.assignments[s].room_id]
        rooms = {state.assignments[s].room_id for s in sids}
        allowed, weight = self._free(key)
        excess = len(rooms) - allowed
        if excess <= 0 or not weight:
            return []
        if key[0] == "p":
            subject = state.problem.promotions[key[1]].code
        else:
            subject = state.problem.sessions[sids[0]].module_name
        return [Violation(self.code, SOFT, excess * weight,
                          f"{subject} change de salle : {len(rooms)} salles différentes.", tuple(sids))]

    def post_rooms(self, ctx: RoomContext) -> None:
        keys = [("p", p) for p in ctx.problem.sessions_of_promotion]
        keys += [("m", m) for m in ctx.problem.sessions_of_module]
        for key in keys:
            sids = [s for s in self._members(ctx.problem, key) if s in ctx.y]
            allowed, weight = self._free(key)
            rooms = sorted({r for s in sids for r in ctx.y[s]})
            if len(rooms) <= allowed or not weight:
                continue
            used = []
            for rid in rooms:
                literals = [ctx.y[s][rid] for s in sids if rid in ctx.y[s]]
                var = ctx.model.new_bool_var("")
                for literal in literals:
                    ctx.model.add_implication(literal, var)
                used.append(var)
            ctx.penalize(self.code, ctx.excess(sum(used), allowed, len(used)), weight)


@register_constraint
class S12RoomSize(_Soft):
    code = "S12"
    name_fr = "Adéquation de la taille de salle"
    description_fr = "Éviter de gaspiller la capacité (un TD ne doit pas occuper un amphi)."
    default_weight = 1
    family = "room"

    def _waste(self, problem: Problem, sid: str, room_id: str) -> int:
        return max(0, problem.rooms[room_id].capacity - problem.sessions[sid].headcount) // 10

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        if not p or not p.room_id:
            return []
        waste = self._waste(state.problem, key, p.room_id)
        if not waste:
            return []
        room = state.problem.rooms[p.room_id]
        return [Violation(self.code, SOFT, waste * self.weight,
                          f"{room.name} ({room.capacity} places) est grande pour {state.problem.describe(key)}.",
                          (key,), (("room", room.id, room.name),))]

    def post_rooms(self, ctx: RoomContext) -> None:
        for sid, variables in ctx.y.items():
            for rid, var in variables.items():
                ctx.penalize(self.code, var, self._waste(ctx.problem, sid, rid) * self.weight)


@register_constraint
class S13DailyBalance(_Soft):
    code = "S13"
    name_fr = "Équilibre de la semaine"
    description_fr = "Réduire l'écart entre la journée la plus chargée et la moins chargée."
    default_weight = 25

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield from state.problem.cohorts_of[sid]

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        loads = {d: len(day_slots(state, key, d)) for d in state.problem.days}
        active = [n for n in loads.values() if n]
        if not active or max(active) == min(active):
            return []
        cohort = state.problem.cohorts[key]
        sids = [s for s in cohort.session_ids if s in state.assignments]
        return [Violation(self.code, SOFT, (max(active) - min(active)) * self.weight,
                          f"{cohort.label} : journées déséquilibrées ({min(active)} à {max(active)} créneaux).",
                          tuple(sids), (("promotion", cohort.promotion_id, cohort.label),))]

    def post(self, ctx: ModelContext) -> None:
        for cid in ctx.problem.cohorts:
            grid = ctx.problem.grids[ctx.cohort_grid(cid)]
            n = len(grid.slots)
            highest = ctx.model.new_int_var(0, n, "")
            lowest = ctx.model.new_int_var(0, n, "")
            for day in ctx.problem.days:
                load = sum(ctx.cohort_busy(cid, day, s.index) for s in grid.slots)
                active = ctx.model.new_bool_var("")
                ctx.model.add(load <= n * active)
                ctx.model.add(highest >= load)
                ctx.model.add(lowest <= load + n * (1 - active))
            ctx.penalize(self.code, highest - lowest, self.weight)


@register_constraint
class S14MinimalPerturbation(_Soft):
    code = "S14"
    name_fr = "Perturbation minimale"
    description_fr = "En réparation ou ré-optimisation, changer le moins possible la version de référence."
    default_weight = 500  # moved session

    class Params(_Params):
        w_room: int = Field(50, ge=0, title="Pénalité par changement de salle")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if sid in state.reference:
            yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p, ref = state.assignments.get(key), state.reference.get(key)
        if not p or not ref:
            return []
        out = []
        if (p.day, p.slot) != (ref.day, ref.slot):
            out.append(Violation(self.code, SOFT, self.weight,
                                 f"{state.problem.describe(key)} a été déplacée.", (key,)))
        if ref.room_id and p.room_id != ref.room_id and self.params.w_room:
            out.append(Violation(self.code, SOFT, self.params.w_room,
                                 f"{state.problem.describe(key)} a changé de salle.", (key,)))
        return out

    def post(self, ctx: ModelContext) -> None:
        for sid, ref in ctx.reference.items():
            var = ctx.starts.get(sid, {}).get((ref.day, ref.slot))
            if var is not None:
                ctx.penalize(self.code, 1 - var, self.weight)

    def post_rooms(self, ctx: RoomContext) -> None:
        for sid, variables in ctx.y.items():
            ref = ctx.reference.get(sid)
            if ref and ref.room_id:
                for rid, var in variables.items():
                    if rid != ref.room_id:
                        ctx.penalize(self.code, var, self.params.w_room)


@register_constraint
class S15TeacherConsecutive(_Soft):
    code = "S15"
    name_fr = "Enseignant : pas plus de 3 séances consécutives"
    description_fr = "Préserver une pause pour les enseignants."
    default_weight = 100

    class Params(_Params):
        max_consecutive: int = Field(3, ge=1, le=6, title="Créneaux consécutifs maximum")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for tid in state.problem.sessions[sid].teacher_ids:
                yield (tid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        grid_code = _teacher_grid(state.problem, key[0])
        occupied = state.occupied_slots(state.by_teacher.get(key, ()), grid_code)
        limit = self.params.max_consecutive
        out = []
        for run in runs_of(occupied, state.problem.grids[grid_code]):
            if len(run) > limit:
                teacher = state.problem.teachers[key[0]]
                sids = tuple(sorted({s for k in run for s in occupied[k]}))
                out.append(Violation(self.code, SOFT, (len(run) - limit) * self.weight,
                                     f"{teacher.name} enchaîne {len(run)} créneaux le {DAY_FR[key[1]]}.",
                                     sids, (("teacher", teacher.id, teacher.name),)))
        return out

    def post(self, ctx: ModelContext) -> None:
        limit = self.params.max_consecutive
        for teacher_id in ctx.problem.sessions_of_teacher:
            grid = ctx.problem.grids[ctx.teacher_grid[teacher_id]]
            for day in ctx.problem.days:
                for window in consecutive_windows(grid, limit + 1):
                    busy = sum(ctx.teacher_busy(teacher_id, day, k) for k in window)
                    ctx.penalize(self.code, ctx.excess(busy, limit, limit + 1), self.weight)


@register_constraint
class S16S1LateDay(_PerSession):
    code = "S16"
    name_fr = "Fin de journée pour le S1"
    description_fr = "Éviter le dernier créneau pour les promotions de S1."
    default_weight = 5
    default_enabled = False

    def units(self, problem: Problem, sid: str, day: str, slot: int) -> tuple[int, str]:
        first_year = any(problem.promotions[p].semester == 1 for p in problem.sessions[sid].promotion_ids)
        grid = problem.grid_of(sid)
        if first_year and any(s.index == grid.slots[-1].index for s in _covered(problem, sid, slot)):
            return self.weight, f"{problem.describe(sid)} (S1) finit en fin de journée."
        return 0, ""


