"""Shared helpers for slot-based rules."""

from collections.abc import Iterable

from app.domain.state import State
from app.domain.time_grid import Grid


def day_slots(state: State, cohort_id: str, day: str) -> dict[int, list[str]]:
    """Occupied slots (of the cohort's grid) on one day."""
    cohort = state.problem.cohorts[cohort_id]
    grid_code = state.problem.promotions[cohort.promotion_id].grid_code
    return state.occupied_slots(state.by_cohort.get((cohort_id, day), ()), grid_code)


def runs_of(indexes: Iterable[int], grid: Grid) -> list[list[int]]:
    """Maximal runs of occupied slots that follow each other without a pause."""
    occupied = set(indexes)
    runs: list[list[int]] = []
    for block in grid.unbroken_blocks():
        run: list[int] = []
        for index in block:
            if index in occupied:
                run.append(index)
            elif run:
                runs.append(run)
                run = []
        if run:
            runs.append(run)
    return runs


def consecutive_windows(grid: Grid, length: int) -> list[list[int]]:
    """All windows of ``length`` slots that follow each other without a pause."""
    return [block[i:i + length] for block in grid.unbroken_blocks() for i in range(len(block) - length + 1)]
