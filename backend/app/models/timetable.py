from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import ID, Base, TenantMixin, UTCDateTime, fk


class TimetableVersion(Base, TenantMixin):
    __tablename__ = "timetable_version"
    term_id: Mapped[str] = mapped_column(ID, fk("term.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")
    parent_version_id: Mapped[str | None] = mapped_column(ID, fk("timetable_version.id", ondelete="SET NULL"))
    profile_id: Mapped[str | None] = mapped_column(ID, fk("constraint_profile.id", ondelete="SET NULL"))
    score_total: Mapped[int] = mapped_column(default=0)
    hard_violations: Mapped[int] = mapped_column(default=0)
    soft_penalty: Mapped[int] = mapped_column(default=0)
    unplaced: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[str | None] = mapped_column(String(200))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Assignment(Base, TenantMixin):
    __tablename__ = "assignment"
    __table_args__ = (
        UniqueConstraint("version_id", "session_id"),
        Index("ix_assignment_version_day", "version_id", "day"),
    )
    version_id: Mapped[str] = mapped_column(ID, fk("timetable_version.id"))
    session_id: Mapped[str] = mapped_column(ID, fk("session.id"))
    day: Mapped[str] = mapped_column(String(3))
    slot_index: Mapped[int]
    room_id: Mapped[str | None] = mapped_column(ID, fk("room.id", ondelete="SET NULL"))
    locked: Mapped[bool] = mapped_column(default=False)
    source: Mapped[str] = mapped_column(String(10), default="SOLVER")  # SOLVER | MANUAL | IMPORT


class ViolationSnapshot(Base, TenantMixin):
    __tablename__ = "violation_snapshot"
    version_id: Mapped[str] = mapped_column(ID, fk("timetable_version.id"), index=True)
    constraint_code: Mapped[str] = mapped_column(String(10))
    severity: Mapped[str] = mapped_column(String(4))
    penalty: Mapped[int] = mapped_column(default=0)
    entities: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    message_fr: Mapped[str] = mapped_column(Text)


class MoveLog(Base, TenantMixin):
    """Server-side undo/redo stack of a simulated version."""

    __tablename__ = "move_log"
    version_id: Mapped[str] = mapped_column(ID, fk("timetable_version.id"), index=True)
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(300))
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # [{session_id, before, after}]
    undone: Mapped[bool] = mapped_column(default=False)
