from sqlalchemy import JSON, Column, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import ID, Base, TenantMixin, fk
from app.models.organization import Promotion, StudentGroup
from app.models.resources import RoomType, Teacher

requirement_audience = Table(
    "session_requirement_audience",
    Base.metadata,
    Column("requirement_id", ID, fk("session_requirement.id"), primary_key=True),
    Column("student_group_id", ID, fk("student_group.id"), primary_key=True),
)

requirement_room_types = Table(
    "session_requirement_room_type",
    Base.metadata,
    Column("requirement_id", ID, fk("session_requirement.id"), primary_key=True),
    Column("room_type_id", ID, fk("room_type.id"), primary_key=True),
)


class Module(Base, TenantMixin):
    __tablename__ = "module"
    __table_args__ = (UniqueConstraint("promotion_id", "code"),)
    promotion_id: Mapped[str] = mapped_column(ID, fk("promotion.id"), index=True)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(250))
    has_repeaters: Mapped[bool] = mapped_column(default=False)
    hours_cm: Mapped[int | None]
    hours_td: Mapped[int | None]
    hours_tp: Mapped[int | None]
    coordinator_teacher_id: Mapped[str | None] = mapped_column(ID, fk("teacher.id", ondelete="SET NULL"))
    promotion: Mapped[Promotion] = relationship(lazy="joined")


class RequirementTeacher(Base):
    __tablename__ = "session_requirement_teacher"
    requirement_id: Mapped[str] = mapped_column(ID, fk("session_requirement.id"), primary_key=True)
    teacher_id: Mapped[str] = mapped_column(ID, fk("teacher.id", ondelete="RESTRICT"), primary_key=True)
    role: Mapped[str] = mapped_column(String(4), default="MAIN")
    teacher: Mapped[Teacher] = relationship(lazy="joined")


class SessionRequirement(Base, TenantMixin):
    __tablename__ = "session_requirement"
    module_id: Mapped[str] = mapped_column(ID, fk("module.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    sessions_per_week: Mapped[int] = mapped_column(default=1)
    duration_slots: Mapped[int] = mapped_column(default=1)
    start_week: Mapped[int] = mapped_column(default=1)
    required_equipment: Mapped[list[str]] = mapped_column(JSON, default=list)
    fixed_room_id: Mapped[str | None] = mapped_column(ID, fk("room.id", ondelete="SET NULL"))
    preferred_room_id: Mapped[str | None] = mapped_column(ID, fk("room.id", ondelete="SET NULL"))
    is_rotation: Mapped[bool] = mapped_column(default=False)
    rotation_groups: Mapped[list[str]] = mapped_column(JSON, default=list)
    rotation_blocks_promo: Mapped[bool] = mapped_column(default=True)
    sharing_key: Mapped[str | None] = mapped_column(String(80), index=True)

    module: Mapped[Module] = relationship(lazy="joined")
    audience: Mapped[list[StudentGroup]] = relationship(secondary=requirement_audience, lazy="selectin")
    room_types: Mapped[list[RoomType]] = relationship(secondary=requirement_room_types, lazy="selectin")
    teachers: Mapped[list[RequirementTeacher]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class Session(Base, TenantMixin):
    """One weekly occurrence to place, materialised by the session expander.

    A shared (mutualised) session has a single row, owned by one of its requirements.
    """

    __tablename__ = "session"
    __table_args__ = (UniqueConstraint("requirement_id", "occurrence_index"),)
    requirement_id: Mapped[str] = mapped_column(ID, fk("session_requirement.id"), index=True)
    term_id: Mapped[str] = mapped_column(ID, fk("term.id"), index=True)
    occurrence_index: Mapped[int]
    label: Mapped[str] = mapped_column(String(300))
    computed_headcount: Mapped[int] = mapped_column(default=0)
    requirement: Mapped[SessionRequirement] = relationship(lazy="joined")
