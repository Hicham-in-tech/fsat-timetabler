from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.core.errors import AppError, ConflictError
from app.domain.constraints.registry import catalog, registry
from app.services import audit
from app.services.profiles import get_profile

router = APIRouter(tags=["constraints"])


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""


class ConfigIn(BaseModel):
    constraint_code: str
    enabled: bool
    mode: Literal["HARD", "SOFT"]
    weight: int = Field(ge=0, le=100_000)
    params: dict[str, Any] = {}


class ConfigsIn(BaseModel):
    configs: list[ConfigIn]
    settings: dict[str, float] = {}


def _profile_view(p: m.ConstraintProfile) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "description": p.description, "is_default": p.is_default}


def _configs_view(p: m.ConstraintProfile) -> dict[str, Any]:
    return {
        "profile": _profile_view(p),
        "configs": sorted(({"constraint_code": c.constraint_code, "enabled": c.enabled, "mode": c.mode,
                            "weight": c.weight, "params": c.params} for c in p.configs),
                          key=lambda c: c["constraint_code"]),
        "settings": {s.key: s.value for s in p.settings},
    }


@router.get("/constraints/catalog")
def get_catalog(_: CurrentUser) -> list[dict[str, Any]]:
    return catalog()


@router.get("/constraint-profiles")
def list_profiles(db: DB, _: CurrentUser) -> list[dict[str, Any]]:
    get_profile(db, None)
    db.commit()
    return [_profile_view(p) for p in db.scalars(select(m.ConstraintProfile).order_by(m.ConstraintProfile.name))]


def _copy(db: DB, source: m.ConstraintProfile, name: str, description: str) -> m.ConstraintProfile:
    if db.scalar(select(m.ConstraintProfile.id).where(m.ConstraintProfile.name == name)):
        raise ConflictError("Un profil porte déjà ce nom.")
    profile = m.ConstraintProfile(name=name, description=description, is_default=False)
    profile.configs = [m.ConstraintConfig(constraint_code=c.constraint_code, enabled=c.enabled, mode=c.mode,
                                          weight=c.weight, params=dict(c.params)) for c in source.configs]
    profile.settings = [m.SolverSetting(key=s.key, value=s.value) for s in source.settings]
    db.add(profile)
    db.flush()
    return profile


@router.post("/constraint-profiles", status_code=201)
def create_profile(body: ProfileIn, db: DB, user: Admin) -> dict[str, Any]:
    profile = _copy(db, get_profile(db, None), body.name, body.description)
    audit.log(db, user, "constraint_profile", "CREATE", profile.id, after=body.model_dump())
    db.commit()
    return _profile_view(profile)


@router.post("/constraint-profiles/{profile_id}/duplicate", status_code=201)
def duplicate_profile(profile_id: str, body: ProfileIn, db: DB, user: Admin) -> dict[str, Any]:
    profile = _copy(db, get_profile(db, profile_id), body.name, body.description)
    audit.log(db, user, "constraint_profile", "DUPLICATE", profile.id, after={"from": profile_id})
    db.commit()
    return _profile_view(profile)


@router.delete("/constraint-profiles/{profile_id}", status_code=204)
def delete_profile(profile_id: str, db: DB, user: Admin) -> None:
    profile = get_profile(db, profile_id)
    if profile.is_default:
        raise ConflictError("Le profil par défaut ne peut pas être supprimé.")
    db.delete(profile)
    audit.log(db, user, "constraint_profile", "DELETE", profile_id)
    db.commit()


@router.get("/constraint-profiles/{profile_id}/configs")
def get_configs(profile_id: str, db: DB, _: CurrentUser) -> dict[str, Any]:
    return _configs_view(get_profile(db, profile_id))


@router.put("/constraint-profiles/{profile_id}/configs")
def put_configs(profile_id: str, body: ConfigsIn, db: DB, user: Admin) -> dict[str, Any]:
    profile = get_profile(db, profile_id)
    existing = {c.constraint_code: c for c in profile.configs}
    before = _configs_view(profile)
    for item in body.configs:
        cls = registry().get(item.constraint_code)
        if not cls:
            raise AppError(f"Contrainte inconnue : {item.constraint_code}.")
        if item.mode not in cls.allowed_modes:
            raise AppError(f"{item.constraint_code} n'accepte pas le mode {item.mode}.")
        try:
            params = cls.Params(**item.params).model_dump()
        except ValidationError as exc:
            raise AppError(f"Paramètres invalides pour {item.constraint_code} : {exc.errors()[0]['msg']}.") from exc
        config = existing.get(item.constraint_code)
        if not config:
            config = m.ConstraintConfig(constraint_code=item.constraint_code)
            profile.configs.append(config)
        config.enabled, config.mode, config.weight, config.params = item.enabled, item.mode, item.weight, params
    settings = {s.key: s for s in profile.settings}
    bounds = {"time_limit_seconds": (5, 3600), "num_workers": (1, 64), "random_seed": (0, 10**9),
              "optimality_gap": (0, 1), "lns_rounds": (0, 10_000)}
    for key, value in body.settings.items():
        if key not in bounds or not bounds[key][0] <= value <= bounds[key][1]:
            raise AppError(f"Réglage du solveur invalide : {key}.")
        stored = value if key == "optimality_gap" else int(value)
        if key in settings:
            settings[key].value = stored
        else:
            profile.settings.append(m.SolverSetting(key=key, value=stored))
    db.flush()
    audit.log(db, user, "constraint_profile", "CONFIGURE", profile.id, before=before, after=body.model_dump())
    db.commit()
    return _configs_view(profile)
