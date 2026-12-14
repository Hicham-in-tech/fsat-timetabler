"""Mutable placement state with the indexes used by the incremental validator."""

from collections import defaultdict
from collections.abc import Iterable, Mapping

from app.domain.problem import Placement, Problem


class State:
    def __init__(
        self,
        problem: Problem,
        assignments: Mapping[str, Placement] | None = None,
        locked: Mapping[str, Placement] | None = None,
        reference: Mapping[str, Placement] | None = None,
    ) -> None:
        self.problem = problem
        self.locked = dict(locked or {})
        self.reference = dict(reference or {})
        self.assignments: dict[str, Placement] = {}
        self.by_teacher: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.by_cohort: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.by_room: dict[tuple[str, str], set[str]] = defaultdict(set)
        for sid, placement in (assignments or {}).items():
            self.place(sid, placement)

    def _buckets(self, sid: str, p: Placement) -> Iterable[set[str]]:
        for tid in self.problem.sessions[sid].teacher_ids:
            yield self.by_teacher[(tid, p.day)]
        for cid in self.problem.cohorts_of[sid]:
            yield self.by_cohort[(cid, p.day)]
        if p.room_id:
            yield self.by_room[(p.room_id, p.day)]

    def place(self, sid: str, placement: Placement | None) -> Placement | None:
        """Place (or unplace when ``placement`` is None) and return the previous placement."""
        previous = self.assignments.pop(sid, None)
        if previous:
            for bucket in self._buckets(sid, previous):
                bucket.discard(sid)
        if placement:
            self.assignments[sid] = placement
            for bucket in self._buckets(sid, placement):
                bucket.add(sid)
        return previous

    def interval(self, sid: str) -> tuple[int, int]:
        return self.problem.interval(sid, self.assignments[sid])

    def occupied_slots(self, sids: Iterable[str], grid_code: str) -> dict[int, list[str]]:
        """slot index -> sessions overlapping that slot of ``grid_code`` (minutes, not indexes)."""
        result: dict[int, list[str]] = {}
        for sid in sorted(sids):
            start, end = self.interval(sid)
            for slot in self.problem.grids[grid_code].slots:
                if slot.start < end and start < slot.end:
                    result.setdefault(slot.index, []).append(sid)
        return result
