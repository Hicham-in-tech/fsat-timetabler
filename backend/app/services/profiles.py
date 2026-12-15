from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.core.errors import NotFoundError
from app.domain.constraints.registry import ConstraintSet, Setting
from app.services.seed import ensure_profile
from app.solver.engine import SolverOptions


def get_profile(db: Session, profile_id: str | None) -> m.ConstraintProfile:
    if profile_id:
        profile = db.get(m.ConstraintProfile, profile_id)
        if not profile:
            raise NotFoundError("Profil de contraintes introuvable.")
        return profile
    profile = db.scalar(select(m.ConstraintProfile).where(m.ConstraintProfile.is_default.is_(True)))
    return profile or ensure_profile(db)


def constraint_set(profile: m.ConstraintProfile) -> ConstraintSet:
    return ConstraintSet({c.constraint_code: Setting(c.enabled, c.mode, c.weight, c.params or {})
                          for c in profile.configs})


def solver_options(profile: m.ConstraintProfile, time_limit: float | None = None) -> SolverOptions:
    values = {s.key: s.value for s in profile.settings}
    options = SolverOptions()
    for name in ("time_limit_seconds", "num_workers", "random_seed", "optimality_gap", "lns_rounds"):
        if name in values:
            setattr(options, name, type(getattr(options, name))(values[name]))
    if time_limit:
        options.time_limit_seconds = time_limit
    return options
