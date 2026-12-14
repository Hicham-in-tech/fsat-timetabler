"""Hard constraints H01–H16."""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from itertools import combinations
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.constraints.base import HARD, SOFT, BaseConstraint, Violation
from app.domain.constraints.registry import register_constraint
from app.domain.constraints.util import consecutive_windows, day_slots, runs_of
from app.domain.problem import Placement, Problem
from app.domain.state import State
from app.domain.time_grid import DAY_FR, fmt_time, overlaps

if TYPE_CHECKING:
    from app.solver.context import ModelContext


class _Params(BaseModel):
    model_config = ConfigDict(extra="ignore")


@register_constraint
class H01PlacedOnce(BaseConstraint):
    code = "H01"
    name_fr = "Chaque séance est placée exactement une fois"
    description_fr = "Toute séance active reçoit un créneau et une salle."

    class Params(_Params):
        allow_unassigned: bool = Field(False, title="Mode secours : autoriser des séances non placées")
        unassigned_penalty: int = Field(10_000, ge=1, title="Pénalité par séance non placée")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        if p and p.room_id:
            return []
        what = "de salle" if p else "de créneau"
        message = f"{state.problem.describe(key)} n'a pas {what}."
        if self.params.allow_unassigned:
            return [Violation(self.code, SOFT, self.params.unassigned_penalty, message, (key,))]
        return [self.violation(message, [key])]

    def post(self, ctx: ModelContext) -> None:
        for sid, variables in ctx.starts.items():
            literals = list(variables.values())
            if self.params.allow_unassigned:
                missing = ctx.model.new_bool_var(f"missing_{sid}")
                ctx.model.add_exactly_one([*literals, missing])
                ctx.penalize(self.code, missing, self.params.unassigned_penalty)
            else:
                ctx.model.add_exactly_one(literals)


class _Overlap(BaseConstraint):
    """Two sessions sharing a resource must not overlap."""

    def _pairs(self, state: State, sids: Iterable[str]) -> list[tuple[str, str]]:
        intervals = {sid: state.interval(sid) for sid in sids}
        return [(a, b) for a, b in combinations(sorted(intervals), 2) if overlaps(*intervals[a], *intervals[b])]


@register_constraint
class H02TeacherNoOverlap(_Overlap):
    code = "H02"
    name_fr = "Pas de chevauchement enseignant"
    description_fr = "Un enseignant ne fait qu'une séance à la fois (la séance mutualisée est une seule séance)."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for tid in state.problem.sessions[sid].teacher_ids:
                yield (tid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        teacher_id, _ = key
        teacher = state.problem.teachers[teacher_id]
        return [
            self.violation(
                f"{teacher.name} a déjà {state.problem.describe(a)} le {state.problem.when_fr(a, state.assignments[a])} "
                f"(en même temps que {state.problem.describe(b)}).",
                [a, b],
                entities=[("teacher", teacher.id, teacher.name)],
            )
            for a, b in self._pairs(state, state.by_teacher.get(key, ()))
        ]

    def post(self, ctx: ModelContext) -> None:
        for sids in ctx.problem.sessions_of_teacher.values():
            for day in ctx.problem.days:
                for segment in ctx.problem.segments[day]:
                    literals = [v for sid in sids for v in ctx.covering(sid, day, segment)]
                    if len(literals) > 1:
                        ctx.model.add_at_most_one(literals)


@register_constraint
class H03AudienceNoOverlap(_Overlap):
    code = "H03"
    name_fr = "Pas de chevauchement d'audience"
    description_fr = "Un groupe d'étudiants ne suit qu'une séance à la fois."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for cid in state.problem.cohorts_of[sid]:
                yield (cid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        cohort = state.problem.cohorts[key[0]]
        return [
            self.violation(
                f"Le groupe {cohort.label} a déjà {state.problem.describe(a)} sur ce créneau "
                f"({state.problem.when_fr(a, state.assignments[a])}), en même temps que {state.problem.describe(b)}.",
                [a, b],
                entities=[("promotion", cohort.promotion_id, cohort.label)],
            )
            for a, b in self._pairs(state, state.by_cohort.get(key, ()))
        ]

    def post(self, ctx: ModelContext) -> None:
        for cohort in ctx.problem.cohorts.values():
            for day in ctx.problem.days:
                for segment in ctx.problem.segments[day]:
                    literals = [v for sid in cohort.session_ids for v in ctx.covering(sid, day, segment)]
                    if len(literals) > 1:
                        ctx.model.add_at_most_one(literals)


@register_constraint
class H04RoomNoOverlap(_Overlap):
    code = "H04"
    name_fr = "Pas de chevauchement de salle (FSAT et pôle)"
    description_fr = "Une salle accueille une séance à la fois, hors créneaux réservés par le pôle."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement and placement.room_id:
            yield (placement.room_id, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        room = state.problem.rooms[key[0]]
        entity = [("room", room.id, room.name)]
        sids = state.by_room.get(key, ())
        out = [
            self.violation(
                f"{room.name} est occupée par {state.problem.describe(a)} le "
                f"{state.problem.when_fr(a, state.assignments[a])}, en même temps que {state.problem.describe(b)}.",
                [a, b],
                entities=entity,
            )
            for a, b in self._pairs(state, sids)
        ]
        for sid in sorted(sids):
            start, end = state.interval(sid)
            owner = room.external_owner(key[1], start, end)
            if owner:
                out.append(
                    self.violation(
                        f"{room.name} est réservée par un autre établissement du pôle ({owner.label}) le "
                        f"{DAY_FR[key[1]]} {fmt_time(owner.start)}–{fmt_time(owner.end)}.",
                        [sid],
                        entities=entity,
                    )
                )
        return out

    def post(self, ctx: ModelContext) -> None:
        """Time phase: aggregated room capacity (Hall condition on the room domains)."""
        problem = ctx.problem
        domains: dict[str, frozenset[str]] = {
            sid: frozenset(problem.room_domain[sid]) for sid in problem.sessions
        }
        # A session cannot start when none of its compatible rooms is available for its whole duration.
        for sid, rooms in domains.items():
            if not rooms:
                continue  # reported by the pre-checks
            grid = problem.grid_of(sid)
            for day, slot in ctx.starts[sid]:
                start, end = grid.interval(slot, problem.sessions[sid].duration)
                if not any(problem.rooms[r].available(day, start, end) for r in rooms):
                    ctx.forbid(sid, day, slot, ("H04_EXTERNAL",))

        sets = {d for d in domains.values() if d}
        unions = {a | b for a, b in combinations(sorted(sets, key=sorted), 2) if a & b}
        unions.add(frozenset().union(*sets) if sets else frozenset())
        for room_set in sorted(sets | unions, key=lambda s: (len(s), sorted(s))):
            members = [sid for sid, d in domains.items() if d and d <= room_set]
            for day in problem.days:
                for segment in problem.segments[day]:
                    literals = [v for sid in members for v in ctx.covering(sid, day, segment)]
                    free = sum(problem.rooms[r].available(day, *segment) for r in room_set)
                    if len(literals) > free:
                        ctx.enforce(ctx.model.add(sum(literals) <= free), ("ROOM_CAPACITY",))


@register_constraint
class H05RoomAvailability(BaseConstraint):
    code = "H05"
    name_fr = "Disponibilité des salles"
    description_fr = "Une salle fermée ne peut pas être utilisée."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        if not p or not p.room_id:
            return []
        room = state.problem.rooms[p.room_id]
        reason = room.closed_reason(p.day, *state.interval(key))
        if not reason:
            return []
        return [self.violation(f"{room.name} est {reason} le {state.problem.when_fr(key, p)}.", [key],
                               entities=[("room", room.id, room.name)])]


@register_constraint
class H06RoomCompatibility(BaseConstraint):
    code = "H06"
    name_fr = "Compatibilité salle / séance"
    description_fr = "Type, capacité, équipements et salle imposée."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        if not p or not p.room_id:
            return []
        room = state.problem.rooms[p.room_id]
        reason = state.problem.room_incompatibility(state.problem.sessions[key], room)
        if not reason:
            return []
        return [self.violation(f"{room.name} ne convient pas à {state.problem.describe(key)} : {reason}.", [key],
                               entities=[("room", room.id, room.name)])]


@register_constraint
class H07TeacherUnavailability(BaseConstraint):
    code = "H07"
    name_fr = "Indisponibilités des enseignants"
    description_fr = "Aucune séance pendant une indisponibilité déclarée (ou une préférence stricte)."

    def _reason(self, state: State, sid: str, day: str, slot: int) -> tuple[str, str] | None:
        s = state.problem.sessions[sid]
        start, end = state.problem.grids[s.grid_code].interval(slot, s.duration)
        for tid in s.teacher_ids:
            teacher = state.problem.teachers[tid]
            for window in teacher.unavailable:
                if window.hits(day, start, end):
                    return tid, f"{teacher.name} est indisponible" + (f" ({window.label})" if window.label else "")
            strict = [p for p in teacher.preferences if p.strict]
            preferred = {p.day for p in strict if p.kind == "PREFERRED_DAY"}
            if preferred and day not in preferred:
                return tid, f"{teacher.name} n'enseigne pas ce jour-là"
            for p in strict:
                if (p.kind == "AVOID_DAY" and p.day == day) or (
                    p.kind == "AVOID_SLOT" and p.slot_index == slot and p.day in (None, day)
                ):
                    return tid, f"{teacher.name} refuse ce créneau"
        return None

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        found = self._reason(state, key, p.day, p.slot) if p else None
        if not p or not found:
            return []
        teacher = state.problem.teachers[found[0]]
        return [self.violation(f"{found[1]} le {state.problem.when_fr(key, p)}.", [key],
                               entities=[("teacher", teacher.id, teacher.name)])]

    def post(self, ctx: ModelContext) -> None:
        state = State(ctx.problem)
        for sid, variables in ctx.starts.items():
            for day, slot in variables:
                found = self._reason(state, sid, day, slot)
                if found:
                    ctx.forbid(sid, day, slot, ("H07", found[0]))


@register_constraint
class H08MaxPerDay(BaseConstraint):
    code = "H08"
    name_fr = "Charge journalière maximale d'une promotion"
    description_fr = "Nombre maximal de créneaux de cours par jour pour un groupe."
    allowed_modes = (HARD, SOFT)
    default_weight = 1000

    class Params(_Params):
        max_slots_per_day: int = Field(4, ge=1, le=6, title="Créneaux maximum par jour")

    def _limit(self, problem: Problem, cohort_id: str) -> int:
        promo = problem.promotions[problem.cohorts[cohort_id].promotion_id]
        return promo.max_slots_per_day or self.params.max_slots_per_day

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for cid in state.problem.cohorts_of[sid]:
                yield (cid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        occupied = day_slots(state, key[0], key[1])
        limit = self._limit(state.problem, key[0])
        if len(occupied) <= limit:
            return []
        cohort = state.problem.cohorts[key[0]]
        sids = sorted({s for v in occupied.values() for s in v})
        return [self.violation(
            f"{cohort.label} a {len(occupied)} créneaux le {DAY_FR[key[1]]} (maximum {limit}).",
            sids, units=len(occupied) - limit, entities=[("promotion", cohort.promotion_id, cohort.label)])]

    def post(self, ctx: ModelContext) -> None:
        for cid in ctx.problem.cohorts:
            grid = ctx.problem.grids[ctx.cohort_grid(cid)]
            limit = self._limit(ctx.problem, cid)
            for day in ctx.problem.days:
                busy = sum(ctx.cohort_busy(cid, day, slot.index) for slot in grid.slots)
                if self.mode == HARD:
                    if len(grid.slots) > limit:
                        ctx.enforce(ctx.model.add(busy <= limit), ("H08", ctx.problem.cohorts[cid].promotion_id))
                else:
                    ctx.penalize(self.code, ctx.excess(busy, limit, len(grid.slots)), self.weight)


@register_constraint
class H09Break(BaseConstraint):
    code = "H09"
    name_fr = "Pause obligatoire"
    description_fr = "Pas plus de N créneaux consécutifs pour un groupe."
    allowed_modes = (HARD, SOFT)
    default_weight = 1000

    class Params(_Params):
        max_consecutive_slots: int = Field(3, ge=1, le=6, title="Créneaux consécutifs maximum")

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            for cid in state.problem.cohorts_of[sid]:
                yield (cid, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        occupied = day_slots(state, key[0], key[1])
        limit = self.params.max_consecutive_slots
        cohort = state.problem.cohorts[key[0]]
        out = []
        grid = state.problem.grids[state.problem.promotions[cohort.promotion_id].grid_code]
        for run in runs_of(occupied, grid):
            if len(run) > limit:
                sids = sorted({s for k in run for s in occupied[k]})
                out.append(self.violation(
                    f"{cohort.label} a {len(run)} créneaux consécutifs sans pause le {DAY_FR[key[1]]}.",
                    sids, units=len(run) - limit, entities=[("promotion", cohort.promotion_id, cohort.label)]))
        return out

    def post(self, ctx: ModelContext) -> None:
        limit = self.params.max_consecutive_slots
        for cid in ctx.problem.cohorts:
            grid = ctx.problem.grids[ctx.cohort_grid(cid)]
            for day in ctx.problem.days:
                for window in consecutive_windows(grid, limit + 1):
                    busy = sum(ctx.cohort_busy(cid, day, k) for k in window)
                    if self.mode == HARD:
                        ctx.enforce(ctx.model.add(busy <= limit), ("H09", ctx.problem.cohorts[cid].promotion_id))
                    else:
                        ctx.penalize(self.code, ctx.excess(busy, limit, limit + 1), self.weight)


@register_constraint
class H10Contiguity(BaseConstraint):
    code = "H10"
    name_fr = "Séances longues contiguës"
    description_fr = "Une séance de plusieurs créneaux reste dans une même demi-journée."

    class Params(_Params):
        midday_slot_enabled: bool = Field(True, title="Créneau 12h–14h utilisable")

    def _allowed(self, problem: Problem, sid: str, slot: int) -> bool:
        s = problem.sessions[sid]
        grid = problem.grids[s.grid_code]
        if not self.params.midday_slot_enabled and any(x.is_midday for x in grid.span(slot, s.duration)):
            return False
        return grid.is_contiguous(slot, s.duration, self.params.midday_slot_enabled)

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        if not p or self._allowed(state.problem, key, p.slot):
            return []
        return [self.violation(
            f"{state.problem.describe(key)} ne peut pas commencer {state.problem.when_fr(key, p)} : "
            "la séance traverserait une coupure.", [key])]

    def post(self, ctx: ModelContext) -> None:
        for sid, variables in ctx.starts.items():
            for day, slot in variables:
                if not self._allowed(ctx.problem, sid, slot):
                    ctx.forbid(sid, day, slot, ("H10",))


class BlockedSlot(BaseModel):
    day: str
    slot_index: int
    label: str = ""


@register_constraint
class H11BlockedSlots(BaseConstraint):
    code = "H11"
    name_fr = "Créneaux interdits globaux"
    description_fr = "Réunions, prière du vendredi, demi-journées fermées, samedi après-midi interdit."
    allowed_modes = (HARD, SOFT)
    default_weight = 1000

    class Params(_Params):
        blocked: list[BlockedSlot] = Field(default_factory=list, title="Créneaux bloqués")
        forbid_saturday_afternoon: bool = Field(False, title="Interdire le samedi après-midi")

    def _reason(self, problem: Problem, sid: str, day: str, slot: int) -> str | None:
        s = problem.sessions[sid]
        covered = problem.grids[s.grid_code].span(slot, s.duration)
        afternoon = any(x.half_day == "PM" for x in covered)
        if afternoon and day == "SAT" and self.params.forbid_saturday_afternoon:
            return "le samedi après-midi est interdit"
        if afternoon and day in problem.days_without_afternoon:
            return f"pas de cours le {DAY_FR[day]} après-midi"
        for b in self.params.blocked:
            if b.day == day and any(x.index == b.slot_index for x in covered):
                return b.label or "créneau bloqué"
        return None

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        p = state.assignments.get(key)
        reason = self._reason(state.problem, key, p.day, p.slot) if p else None
        if not p or not reason:
            return []
        return [self.violation(f"{state.problem.describe(key)} : {reason} ({state.problem.when_fr(key, p)}).", [key])]

    def post(self, ctx: ModelContext) -> None:
        for sid, variables in ctx.starts.items():
            for (day, slot), var in variables.items():
                if self._reason(ctx.problem, sid, day, slot):
                    if self.mode == HARD:
                        ctx.forbid(sid, day, slot, ("H11",))
                    else:
                        ctx.penalize(self.code, var, self.weight)


@register_constraint
class H12Locked(BaseConstraint):
    code = "H12"
    name_fr = "Séances verrouillées"
    description_fr = "Une séance épinglée ne bouge pas."

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        yield sid

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        locked = state.locked.get(key)
        p = state.assignments.get(key)
        if not locked or (p and (p.day, p.slot) == (locked.day, locked.slot)
                          and (not locked.room_id or p.room_id == locked.room_id)):
            return []
        return [self.violation(
            f"{state.problem.describe(key)} est verrouillée le {state.problem.when_fr(key, locked)}.", [key])]

    def post(self, ctx: ModelContext) -> None:
        for sid, locked in ctx.locked.items():
            var = ctx.starts.get(sid, {}).get((locked.day, locked.slot))
            if var is not None:
                ctx.enforce(ctx.model.add(var == 1), ("H12", sid))


@register_constraint
class H13Pathway(BaseConstraint):
    code = "H13"
    name_fr = "Non-chevauchement des promotions liées (S1↔S3, S3↔S5)"
    description_fr = (
        "Les séances de deux promotions consécutives d'un même parcours ne se chevauchent pas, pour les "
        "étudiants qui doivent encore valider des modules du semestre précédent."
    )
    allowed_modes = (HARD, SOFT)
    default_mode = SOFT
    default_weight = 1000

    class Params(_Params):
        scope: str = Field("all_sessions", pattern="^(all_sessions|cm_only|modules_with_debt)$", title="Portée")

    def _sessions(self, problem: Problem, promotion_id: str, is_source: bool) -> list[str]:
        sids = problem.sessions_of_promotion.get(promotion_id, ())
        if self.params.scope == "cm_only":
            return [s for s in sids if problem.sessions[s].kind.startswith("CM")]
        if self.params.scope == "modules_with_debt" and is_source:
            return [s for s in sids if promotion_id in problem.sessions[s].repeater_promotions]
        return list(sids)

    def _unshared(self, problem: Problem, source: str, target: str) -> tuple[list[str], list[str]]:
        """Sessions of each side, without those shared by both: they are attended once, and a clash
        between a shared session and another one is already an audience overlap (H03)."""
        first = self._sessions(problem, source, True)
        second = self._sessions(problem, target, False)
        shared = set(first) & set(second)
        return [s for s in first if s not in shared], [s for s in second if s not in shared]

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        if placement:
            promos = state.problem.sessions[sid].promotion_ids
            for index, (a, b) in enumerate(state.problem.links):
                if a in promos or b in promos:
                    yield (index, placement.day)

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        index, day = key
        problem = state.problem
        source, target = problem.links[index]
        grid_code = problem.promotions[source].grid_code

        def busy(sids: list[str]) -> dict[int, list[str]]:
            return state.occupied_slots(
                [s for s in sids if s in state.assignments and state.assignments[s].day == day], grid_code)

        first_sids, second_sids = self._unshared(problem, source, target)
        first, second = busy(first_sids), busy(second_sids)
        out = []
        p_from, p_to = problem.promotions[source], problem.promotions[target]
        for slot_index in sorted(first.keys() & second.keys()):
            slot = problem.grids[grid_code].slot(slot_index)
            assert slot
            out.append(self.violation(
                f"{p_to.code} a cours le {DAY_FR[day]} {slot.label} : des étudiants de {p_to.code} qui doivent "
                f"encore des modules de {p_from.code} ne pourraient pas assister aux deux.",
                sorted({*first[slot_index], *second[slot_index]}),
                entities=[("promotion", source, p_from.code), ("promotion", target, p_to.code)]))
        return out

    def post(self, ctx: ModelContext) -> None:
        problem = ctx.problem
        for source, target in problem.links:
            first, second = self._unshared(problem, source, target)
            grid = problem.grids[problem.promotions[source].grid_code]
            for day in problem.days:
                for slot in grid.slots:
                    a = ctx.promotion_busy(source, first, day, slot.index)
                    b = ctx.promotion_busy(source, second, day, slot.index)
                    if isinstance(a, int) or isinstance(b, int):
                        continue
                    if self.mode == HARD:
                        ctx.enforce(ctx.model.add(a + b <= 1), ("H13", source, target))
                    else:
                        ctx.penalize(self.code, ctx.both(a, b), self.weight)


@register_constraint
class H14Shared(BaseConstraint):
    code = "H14"
    name_fr = "Séances mutualisées"
    description_fr = "Garantie par la structure : une séance mutualisée est une seule séance."


@register_constraint
class H15Rotation(BaseConstraint):
    code = "H15"
    name_fr = "Rotation des TP"
    description_fr = "Garantie par la structure : la rotation est une séance hebdomadaire qui bloque son audience."


@register_constraint
class H16CmBeforeTd(BaseConstraint):
    code = "H16"
    name_fr = "CM avant TD/TP dans la semaine"
    description_fr = "Le cours magistral d'un module précède ses TD et TP."
    allowed_modes = (HARD, SOFT)
    default_weight = 100
    default_enabled = False

    def _pairs(self, problem: Problem, module_id: str) -> list[tuple[str, str]]:
        sids = problem.sessions_of_module.get(module_id, ())
        cms = [s for s in sids if problem.sessions[s].kind == "CM"]
        others = [s for s in sids if problem.sessions[s].kind in ("TD", "TP", "TD_TP")]
        return [(c, o) for c in cms for o in others if problem.sessions[c].audience & problem.sessions[o].audience]

    @staticmethod
    def _order(state: State, sid: str) -> tuple[int, int]:
        return state.problem.days.index(state.assignments[sid].day), state.interval(sid)[0]

    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        s = state.problem.sessions[sid]
        yield from (s.module_ids or (s.module_id,))

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        problem = state.problem
        out = []
        for cm, other in self._pairs(problem, key):
            if cm in state.assignments and other in state.assignments:
                if self._order(state, other) <= self._order(state, cm):
                    out.append(self.violation(
                        f"{problem.describe(other)} a lieu avant le cours magistral dans la semaine.", [cm, other]))
        return out

    def post(self, ctx: ModelContext) -> None:
        problem = ctx.problem
        for module_id in problem.sessions_of_module:
            for cm, other in self._pairs(problem, module_id):
                def position(sid: str) -> Any:
                    grid = problem.grid_of(sid)
                    return sum((problem.days.index(d) * 1440 + grid.span(k, 1)[0].start) * v
                               for (d, k), v in ctx.starts[sid].items())

                if self.mode == HARD:
                    ctx.enforce(ctx.model.add(position(cm) + 1 <= position(other)), ("H16", module_id))
                else:
                    late = ctx.model.new_bool_var("")
                    ctx.model.add(position(cm) + 1 <= position(other)).only_enforce_if(late.Not())
                    ctx.penalize(self.code, late, self.weight)
