"""Constraint framework: one class per rule, used by both the validator and the solver.

A rule splits the timetable into local *scopes* (keys), e.g. (teacher, day).
``evaluate`` scores one scope, so the validator only re-evaluates the scopes a move touches.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict

from app.domain.problem import Placement
from app.domain.state import State

if TYPE_CHECKING:
    from app.solver.context import ModelContext, RoomContext

HARD = "HARD"
SOFT = "SOFT"


class NoParams(BaseModel):
    model_config = ConfigDict(extra="ignore")


@dataclass(frozen=True)
class Violation:
    code: str
    severity: str
    penalty: int
    message_fr: str
    sessions: tuple[str, ...] = ()
    entities: tuple[tuple[str, str, str], ...] = field(default=())  # (type, id, label)
    suggestion_fr: str = ""

    @property
    def identity(self) -> tuple[str, str, tuple[str, ...]]:
        return (self.code, self.message_fr, tuple(sorted(self.sessions)))

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "penalty": self.penalty,
            "message_fr": self.message_fr,
            "sessions": list(self.sessions),
            "entities": [{"type": t, "id": i, "label": label} for t, i, label in self.entities],
            "suggestion_fr": self.suggestion_fr,
        }


class BaseConstraint:
    code: ClassVar[str]
    name_fr: ClassVar[str]
    description_fr: ClassVar[str]
    allowed_modes: ClassVar[tuple[str, ...]] = (HARD,)
    default_mode: ClassVar[str] = HARD
    default_weight: ClassVar[int] = 0
    default_enabled: ClassVar[bool] = True
    family: ClassVar[str] = "time"  # time | room  (which solver phase owns its penalties)
    Params: ClassVar[type[BaseModel]] = NoParams

    def __init__(self, mode: str | None = None, weight: int | None = None, params: dict[str, Any] | None = None):
        requested = mode or self.default_mode
        self.mode = requested if requested in self.allowed_modes else self.default_mode
        self.weight = self.default_weight if weight is None else weight
        self.params: Any = self.Params(**(params or {}))

    # ----- validator side -----
    def keys_for(self, state: State, sid: str, placement: Placement | None) -> Iterable[Hashable]:
        """Scopes affected by session ``sid`` being at ``placement``."""
        return ()

    def evaluate(self, state: State, key: Any) -> list[Violation]:
        return []

    def all_keys(self, state: State) -> list[Hashable]:
        keys: dict[Hashable, None] = {}
        for sid in sorted(state.problem.sessions):
            for key in self.keys_for(state, sid, state.assignments.get(sid)):
                keys[key] = None
        return list(keys)

    def check(self, state: State, sid: str) -> list[Violation]:
        """Violations involving one session."""
        out: list[Violation] = []
        for key in dict.fromkeys(self.keys_for(state, sid, state.assignments.get(sid))):
            out.extend(v for v in self.evaluate(state, key) if sid in v.sessions)
        return out

    # ----- solver side -----
    def post(self, ctx: ModelContext) -> None:
        """Add constraints or penalties to the CP-SAT time model."""

    def post_rooms(self, ctx: RoomContext) -> None:
        """Add penalties to the CP-SAT room model (times already fixed)."""

    # ----- helpers -----
    def violation(
        self,
        message: str,
        sessions: Iterable[str],
        units: int = 1,
        weight: int | None = None,
        entities: Iterable[tuple[str, str, str]] = (),
        suggestion: str = "",
    ) -> Violation:
        penalty = 0 if self.mode == HARD else (self.weight if weight is None else weight) * units
        return Violation(self.code, self.mode, penalty, message, tuple(sessions), tuple(entities), suggestion)
