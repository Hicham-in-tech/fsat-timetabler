from datetime import datetime
from typing import Any

from sqlalchemy import JSON, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import ID, Base, IdMixin, TenantMixin, UTCDateTime, fk, utcnow


class Role(Base, IdMixin):
    __tablename__ = "role"
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))


class User(Base, TenantMixin):
    __tablename__ = "user"
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(default=True)
    roles: Mapped[list[Role]] = relationship(secondary="user_role", lazy="selectin")


class UserRole(Base):
    __tablename__ = "user_role"
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)
    user_id: Mapped[str] = mapped_column(ID, fk("user.id"), primary_key=True)
    role_id: Mapped[str] = mapped_column(ID, fk("role.id"), primary_key=True)


class AuditLog(Base, TenantMixin):
    __tablename__ = "audit_log"
    user_id: Mapped[str | None] = mapped_column(ID)
    user_email: Mapped[str | None] = mapped_column(String(200))
    entity: Mapped[str] = mapped_column(String(60), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(30))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class ImportBatch(Base, TenantMixin):
    __tablename__ = "import_batch"
    kind: Mapped[str] = mapped_column(String(24))
    filename: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(12), default="PENDING")  # PENDING|READY|INVALID|COMMITTED|CANCELLED
    term_id: Mapped[str | None] = mapped_column(ID)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    issues: Mapped[list["ImportIssue"]] = relationship(cascade="all, delete-orphan")


class ImportIssue(Base, TenantMixin):
    __tablename__ = "import_issue"
    batch_id: Mapped[str] = mapped_column(ID, fk("import_batch.id"), index=True)
    sheet: Mapped[str] = mapped_column(String(60))
    row: Mapped[int | None]
    column: Mapped[str | None] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(7))  # ERROR | WARNING
    message_fr: Mapped[str] = mapped_column(String(600))
    value: Mapped[str | None] = mapped_column(String(300))
    suggestion: Mapped[str | None] = mapped_column(String(300))
