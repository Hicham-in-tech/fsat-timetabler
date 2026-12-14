from datetime import date
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import ID, Base, IdMixin, TenantMixin, fk


class Establishment(Base, IdMixin):
    __tablename__ = "establishment"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    logo_path: Mapped[str | None] = mapped_column(String(400))
    header_lines: Mapped[list[str]] = mapped_column(JSON, default=list)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AcademicYear(Base, TenantMixin):
    __tablename__ = "academic_year"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]


class Term(Base, TenantMixin):
    __tablename__ = "term"
    __table_args__ = (UniqueConstraint("academic_year_id", "parity"),)
    academic_year_id: Mapped[str] = mapped_column(ID, fk("academic_year.id"))
    parity: Mapped[str] = mapped_column(String(4))  # ODD | EVEN
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
    holidays: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    academic_year: Mapped[AcademicYear] = relationship(lazy="joined")


class Department(Base, TenantMixin):
    __tablename__ = "department"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))


class Program(Base, TenantMixin):
    __tablename__ = "program"
    __table_args__ = (UniqueConstraint("establishment_id", "code"),)
    department_id: Mapped[str | None] = mapped_column(ID, fk("department.id", ondelete="SET NULL"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    level: Mapped[str] = mapped_column(String(10), default="LICENCE")
    color_hex: Mapped[str] = mapped_column(String(7), default="#64748B")


class Promotion(Base, TenantMixin):
    __tablename__ = "promotion"
    __table_args__ = (UniqueConstraint("term_id", "code"),)
    program_id: Mapped[str | None] = mapped_column(ID, fk("program.id", ondelete="SET NULL"))
    term_id: Mapped[str] = mapped_column(ID, fk("term.id"), index=True)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    semester_number: Mapped[int]
    headcount: Mapped[int] = mapped_column(default=60)
    headcount_estimated: Mapped[bool] = mapped_column(default=False)
    time_grid_id: Mapped[str] = mapped_column(ID, ForeignKey("time_grid.id"))
    max_slots_per_day: Mapped[int | None]
    is_common_core: Mapped[bool] = mapped_column(default=False)
    attached_programs: Mapped[list[str]] = mapped_column(JSON, default=list)
    program: Mapped[Program | None] = relationship(lazy="joined")
    groups: Mapped[list["StudentGroup"]] = relationship(
        back_populates="promotion", cascade="all, delete-orphan", order_by="StudentGroup.code"
    )


class StudentGroup(Base, TenantMixin):
    __tablename__ = "student_group"
    __table_args__ = (UniqueConstraint("promotion_id", "code"),)
    promotion_id: Mapped[str] = mapped_column(ID, fk("promotion.id"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(80))
    headcount: Mapped[int | None]
    is_whole_promotion: Mapped[bool] = mapped_column(default=False)
    promotion: Mapped[Promotion] = relationship(back_populates="groups")


class PathwayLink(Base, TenantMixin):
    __tablename__ = "pathway_link"
    __table_args__ = (UniqueConstraint("from_promotion_id", "to_promotion_id"),)
    from_promotion_id: Mapped[str] = mapped_column(ID, fk("promotion.id"))
    to_promotion_id: Mapped[str] = mapped_column(ID, fk("promotion.id"))
    kind: Mapped[str] = mapped_column(String(30), default="DEBT_CARRYOVER")
