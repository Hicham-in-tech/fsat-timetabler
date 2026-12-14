"""Constraint registry: rules are data. Adding one = one class + ``@register_constraint``."""

import importlib
import pkgutil
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.domain.constraints.base import BaseConstraint

_REGISTRY: dict[str, type[BaseConstraint]] = {}


def register_constraint[C: type[BaseConstraint]](cls: C) -> C:
    if cls.code in _REGISTRY:
        raise ValueError(f"constraint {cls.code} registered twice")
    _REGISTRY[cls.code] = cls
    return cls


def registry() -> dict[str, type[BaseConstraint]]:
    """All registered constraints, ordered H01..H16 then S01..S16. Modules are auto-discovered."""
    package = importlib.import_module("app.domain.constraints")
    for module in pkgutil.iter_modules(package.__path__):
        importlib.import_module(f"app.domain.constraints.{module.name}")
    return dict(sorted(_REGISTRY.items()))


@dataclass(frozen=True)
class Setting:
    enabled: bool
    mode: str
    weight: int
    params: Mapping[str, Any] = field(default_factory=dict)


class ConstraintSet:
    """The constraints of one profile, instantiated with their configuration."""

    def __init__(self, settings: Mapping[str, Setting] | None = None) -> None:
        self.items: dict[str, BaseConstraint] = {}
        for code, cls in registry().items():
            s = (settings or {}).get(code)
            if s is None:
                if cls.default_enabled:
                    self.items[code] = cls()
            elif s.enabled:
                self.items[code] = cls(s.mode, s.weight, dict(s.params))

    def __iter__(self) -> Iterator[BaseConstraint]:
        return iter(self.items.values())

    def get(self, code: str) -> BaseConstraint | None:
        return self.items.get(code)

    def with_overrides(self, **overrides: Setting) -> "ConstraintSet":
        base = {c.code: Setting(True, c.mode, c.weight, c.params.model_dump()) for c in self}
        disabled = {code: Setting(False, cls.default_mode, 0) for code, cls in registry().items() if code not in base}
        return ConstraintSet({**disabled, **base, **overrides})


def catalog() -> list[dict[str, Any]]:
    return [
        {
            "code": code,
            "name_fr": cls.name_fr,
            "description_fr": cls.description_fr,
            "allowed_modes": list(cls.allowed_modes),
            "default_mode": cls.default_mode,
            "default_weight": cls.default_weight,
            "default_enabled": cls.default_enabled,
            "params_schema": cls.Params.model_json_schema(),
            "default_params": cls.Params().model_dump(),
        }
        for code, cls in registry().items()
    ]
