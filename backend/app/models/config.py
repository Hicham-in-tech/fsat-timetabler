from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import ID, Base, TenantMixin, UTCDateTime, fk


class ConstraintProfile(Base, TenantMixin):
    __tablename__ = "constraint_profile"
    __table_args__ = (UniqueConstraint("establishment_id", "name"),)
    name: Mapped[str] = mapped_column(String(120))
    is_default: Mapped[bool] = mapped_column(default=False)
    description: Mapped[str] = mapped_column(String(500), default="")
    configs: Mapped[list["ConstraintConfig"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    settings: Mapped[list["SolverSetting"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class ConstraintConfig(Base, TenantMixin):
    __tablename__ = "constraint_config"
    __table_args__ = (UniqueConstraint("profile_id", "constraint_code"),)
    profile_id: Mapped[str] = mapped_column(ID, fk("constraint_profile.id"), index=True)
    constraint_code: Mapped[str] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(default=True)
    mode: Mapped[str] = mapped_column(String(4))
    weight: Mapped[int] = mapped_column(default=0)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SolverSetting(Base, TenantMixin):
    __tablename__ = "solver_settings"
    __table_args__ = (UniqueConstraint("profile_id", "key"),)
    profile_id: Mapped[str] = mapped_column(ID, fk("constraint_profile.id"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    value: Mapped[Any] = mapped_column(JSON)


class SolverJob(Base, TenantMixin):
    __tablename__ = "solver_job"
    term_id: Mapped[str] = mapped_column(ID, fk("term.id"), index=True)
    version_id: Mapped[str | None] = mapped_column(ID, fk("timetable_version.id", ondelete="SET NULL"))
    profile_id: Mapped[str | None] = mapped_column(ID, fk("constraint_profile.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12), default="QUEUED")
    request: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    progress: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    log: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
