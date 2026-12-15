"""Idempotent bootstrap: establishment, super admin, default profile and demo data."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import FSAT_ID
from app.domain.constraints.registry import registry
from app.domain.time_grid import DAYS
from app.importers import excel_template as xl
from app.services.expander import expand_sessions

ROLES = {"SUPER_ADMIN": "Super administrateur", "DEPT_HEAD": "Chef de département", "TEACHER": "Enseignant",
         "VIEWER": "Lecteur"}
DEFAULT_SOLVER_SETTINGS = {"time_limit_seconds": 90, "num_workers": 8, "random_seed": 42, "optimality_gap": 0.01,
                           "lns_rounds": 200}
DEMO_WORKBOOK = "templates/FSAT_import_donnees_reelles_2026_2027_corrige.xlsx"  # see scripts/fix_tp_blocks.py


def ensure_base(db: Session) -> None:
    settings = get_settings()
    if not db.get(m.Establishment, FSAT_ID):
        db.add(m.Establishment(
            id=FSAT_ID, code="FSAT", name="Faculté des Sciences Appliquées de Taroudant",
            header_lines=["Université Ibn Zohr", "Faculté des Sciences Appliquées de Taroudant",
                          "كلية العلوم التطبيقية بتارودانت"]))
        db.flush()
    roles = {r.code: r for r in db.scalars(select(m.Role))}
    for code, name in ROLES.items():
        if code not in roles:
            roles[code] = m.Role(code=code, name=name)
            db.add(roles[code])
    if not db.scalar(select(func.count()).select_from(m.User)):
        db.add(m.User(email=settings.admin_email.lower(), full_name="Super administrateur",
                      password_hash=hash_password(settings.admin_password), roles=[roles["SUPER_ADMIN"]]))
    existing_days = set(db.scalars(select(m.WorkingDay.day)))
    for day in DAYS:
        if day not in existing_days:
            db.add(m.WorkingDay(day=day))
    xl.ensure_room_types(db)
    ensure_profile(db)
    db.flush()


def ensure_profile(db: Session) -> m.ConstraintProfile:
    profile = db.scalar(select(m.ConstraintProfile).where(m.ConstraintProfile.is_default.is_(True)))
    if not profile:
        profile = m.ConstraintProfile(name="Standard", is_default=True,
                                      description="Réglage de référence du catalogue de contraintes.")
        db.add(profile)
        db.flush()
    for p in db.scalars(select(m.ConstraintProfile)):
        known = {c.constraint_code for c in p.configs}
        for code, cls in registry().items():
            if code not in known:
                p.configs.append(m.ConstraintConfig(
                    constraint_code=code, enabled=cls.default_enabled, mode=cls.default_mode,
                    weight=cls.default_weight, params=cls.Params().model_dump()))
        keys = {s.key for s in p.settings}
        for key, value in DEFAULT_SOLVER_SETTINGS.items():
            if key not in keys:
                p.settings.append(m.SolverSetting(key=key, value=value))
    return profile


def load_demo(db: Session) -> str | None:
    """Import the real 2026-2027 workbook when the database has no promotion yet."""
    if db.scalar(select(func.count()).select_from(m.Promotion)):
        return db.scalar(select(m.Term.id))
    path = get_settings().data_dir / DEMO_WORKBOOK
    if not path.exists():
        return None
    tables, issues = xl.read_file(path.read_bytes(), path.name)
    data, more = xl.validate(tables, xl.known_codes(db, None))
    errors = [i for i in issues + more if i.severity == "ERROR"]
    if errors:
        raise RuntimeError("Demo workbook rejected:\n" + "\n".join(
            f"{i.sheet} l.{i.row} {i.column}: {i.message_fr}" for i in errors[:20]))
    term_id = xl.commit(db, data)
    expand_sessions(db, term_id)
    return term_id


def seed(db: Session, demo: bool = True) -> str | None:
    ensure_base(db)
    term_id = load_demo(db) if demo else None
    db.commit()
    return term_id
