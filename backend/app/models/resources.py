"""Time grids, rooms and teachers."""

from sqlalchemy import JSON, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import ID, Base, TenantMixin, fk


class TimeGrid(Base, TenantMixin):
    __tablename__ = "time_grid"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(120))
    slots: Mapped[list["TimeSlot"]] = relationship(
        cascade="all, delete-orphan", order_by="TimeSlot.index", lazy="selectin"
    )


class TimeSlot(Base, TenantMixin):
    __tablename__ = "time_slot"
    __table_args__ = (UniqueConstraint("time_grid_id", "index"),)
    time_grid_id: Mapped[str] = mapped_column(ID, fk("time_grid.id"))
    index: Mapped[int]
    start_minute: Mapped[int]
    end_minute: Mapped[int]
    half_day: Mapped[str] = mapped_column(String(2))
    is_midday: Mapped[bool] = mapped_column(default=False)
    label: Mapped[str] = mapped_column(String(20))


class WorkingDay(Base, TenantMixin):
    __tablename__ = "working_day"
    __table_args__ = (UniqueConstraint("establishment_id", "day"),)
    day: Mapped[str] = mapped_column(String(3))
    enabled: Mapped[bool] = mapped_column(default=True)
    afternoon_enabled: Mapped[bool] = mapped_column(default=True)


class RoomType(Base, TenantMixin):
    __tablename__ = "room_type"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(80))
    is_bookable: Mapped[bool] = mapped_column(default=True)


class Room(Base, TenantMixin):
    __tablename__ = "room"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    room_type_id: Mapped[str] = mapped_column(ID, fk("room_type.id", ondelete="RESTRICT"))
    capacity: Mapped[int] = mapped_column(default=40)
    capacity_estimated: Mapped[bool] = mapped_column(default=False)
    equipment: Mapped[list[str]] = mapped_column(JSON, default=list)
    building: Mapped[str | None] = mapped_column(String(80))
    is_exam_room: Mapped[bool] = mapped_column(default=False)
    shared_with_pole: Mapped[bool] = mapped_column(default=True)
    active: Mapped[bool] = mapped_column(default=True)
    notes: Mapped[str | None] = mapped_column(String(500))
    room_type: Mapped[RoomType] = relationship(lazy="joined")


class RoomAvailability(Base, TenantMixin):
    __tablename__ = "room_availability"
    room_id: Mapped[str] = mapped_column(ID, fk("room.id"), index=True)
    day: Mapped[str] = mapped_column(String(3))
    start_minute: Mapped[int]
    end_minute: Mapped[int]
    kind: Mapped[str] = mapped_column(String(6), default="CLOSED")  # OPEN | CLOSED


class ExternalReservation(Base, TenantMixin):
    __tablename__ = "external_reservation"
    __table_args__ = (Index("ix_external_reservation_room_day", "room_id", "day"),)
    room_id: Mapped[str] = mapped_column(ID, fk("room.id"))
    term_id: Mapped[str] = mapped_column(ID, fk("term.id"))
    day: Mapped[str] = mapped_column(String(3))
    start_minute: Mapped[int]
    end_minute: Mapped[int]
    owner_label: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(20), default="MANUAL")  # POLE_IMPORT | MANUAL
    import_batch_id: Mapped[str | None] = mapped_column(ID)


class Teacher(Base, TenantMixin):
    __tablename__ = "teacher"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(10), default="Pr.")
    first_name: Mapped[str] = mapped_column(String(80), default="")
    last_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(200))
    department_id: Mapped[str | None] = mapped_column(ID, fk("department.id", ondelete="SET NULL"))
    seniority_years: Mapped[int | None]
    priority: Mapped[int | None]
    max_slots_per_day: Mapped[int | None]
    max_slots_per_week: Mapped[int | None]
    is_external: Mapped[bool] = mapped_column(default=False)
    active: Mapped[bool] = mapped_column(default=True)

    @property
    def display_name(self) -> str:
        initial = f"{self.first_name.rstrip('.')}. " if self.first_name else ""
        return f"{self.title} {initial}{self.last_name}".strip()


class TeacherUnavailability(Base, TenantMixin):
    __tablename__ = "teacher_unavailability"
    __table_args__ = (Index("ix_teacher_unavailability_teacher_day", "teacher_id", "day"),)
    teacher_id: Mapped[str] = mapped_column(ID, fk("teacher.id"))
    day: Mapped[str] = mapped_column(String(3))
    start_minute: Mapped[int]
    end_minute: Mapped[int]
    reason: Mapped[str | None] = mapped_column(String(200))
    recurrence: Mapped[str] = mapped_column(String(10), default="WEEKLY")


class TeacherPreference(Base, TenantMixin):
    __tablename__ = "teacher_preference"
    teacher_id: Mapped[str] = mapped_column(ID, fk("teacher.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    day: Mapped[str | None] = mapped_column(String(3))
    slot_index: Mapped[int | None]
    weight_override: Mapped[int | None]
    strict: Mapped[bool] = mapped_column(default=False)
