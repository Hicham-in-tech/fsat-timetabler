"""Real time: a session occupies a [start, end) interval in minutes within a day.

Several grids coexist (Licence, Master), so overlaps are always computed in minutes,
never on slot indexes.
"""

import re
from dataclasses import dataclass

DAYS: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
DAY_FR: dict[str, str] = {
    "MON": "lundi",
    "TUE": "mardi",
    "WED": "mercredi",
    "THU": "jeudi",
    "FRI": "vendredi",
    "SAT": "samedi",
}
DAY_ABBR_FR: dict[str, str] = {"LUN": "MON", "MAR": "TUE", "MER": "WED", "JEU": "THU", "VEN": "FRI", "SAM": "SAT"}
DAY_TO_ABBR: dict[str, str] = {v: k for k, v in DAY_ABBR_FR.items()}


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def parse_time(value: object) -> int:
    """Parse ``8H``, ``08:00``, ``8h30`` or a ``datetime.time`` into minutes after midnight."""
    if hasattr(value, "hour") and hasattr(value, "minute"):
        return int(value.hour) * 60 + int(value.minute)
    text = str(value).strip().lower()
    match = re.fullmatch(r"(\d{1,2})\s*(?:[h:]\s*(\d{2})?)?(?::\d{2})?", text)
    if not match:
        raise ValueError(f"heure illisible : {value!r}")
    hours, minutes = int(match.group(1)), int(match.group(2) or 0)
    if hours > 23 and not (hours == 24 and minutes == 0) or minutes > 59:
        raise ValueError(f"heure hors limites : {value!r}")
    return hours * 60 + minutes


def fmt_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(frozen=True)
class Slot:
    index: int
    start: int
    end: int
    half_day: str  # AM | PM
    is_midday: bool = False

    @property
    def label(self) -> str:
        return f"{fmt_time(self.start)}–{fmt_time(self.end)}"


@dataclass(frozen=True)
class Grid:
    code: str
    slots: tuple[Slot, ...]

    def slot(self, index: int) -> Slot | None:
        for s in self.slots:
            if s.index == index:
                return s
        return None

    def unbroken_blocks(self, max_break: int = 30) -> list[list[int]]:
        """Slot indexes grouped into stretches without a real pause (the Master lunch break splits them)."""
        blocks: list[list[int]] = []
        previous: Slot | None = None
        for s in sorted(self.slots, key=lambda x: x.start):
            if previous and s.start - previous.end <= max_break:
                blocks[-1].append(s.index)
            else:
                blocks.append([s.index])
            previous = s
        return blocks

    def span(self, start_index: int, duration: int) -> tuple[Slot, ...]:
        """The consecutive slots covered from ``start_index``; shorter than ``duration`` if it overflows."""
        wanted = range(start_index, start_index + duration)
        return tuple(s for s in self.slots if s.index in wanted)

    def interval(self, start_index: int, duration: int) -> tuple[int, int]:
        covered = self.span(start_index, duration)
        if not covered:
            raise ValueError(f"créneau {start_index} absent de la grille {self.code}")
        return covered[0].start, covered[-1].end

    def is_contiguous(self, start_index: int, duration: int, midday_enabled: bool = True) -> bool:
        """H10: a multi-slot session stays inside one half day."""
        covered = self.span(start_index, duration)
        if len(covered) != duration:
            return False
        if duration == 1:
            return True
        if len({s.half_day for s in covered}) != 1:
            return False
        return midday_enabled or not any(s.is_midday for s in covered)
