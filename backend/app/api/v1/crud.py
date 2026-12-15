"""Generic CRUD (list, create, read, patch, delete) for the reference tables."""

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, create_model
from sqlalchemy import JSON, Select, String, func, or_, select
from sqlalchemy.orm import Session

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.core.errors import AppError, ConflictError, NotFoundError
from app.services import audit
from app.services.cache import bump_revision

HIDDEN = {"establishment_id"}
READ_ONLY = {"id", "created_at", "updated_at", "establishment_id"}


def serialize(obj: Any) -> dict[str, Any]:
    out = {}
    for column in obj.__table__.columns:
        if column.name in HIDDEN:
            continue
        value = getattr(obj, column.name)
        out[column.name] = value.isoformat() if isinstance(value, datetime | date) else value
    return out


def _schemas(model: type, extra: dict[str, Any]) -> tuple[type[BaseModel], type[BaseModel]]:
    create: dict[str, Any] = {}
    patch: dict[str, Any] = {}
    for column in model.__table__.columns:  # type: ignore[attr-defined]
        if column.name in READ_ONLY:
            continue
        python_type = Any if isinstance(column.type, JSON) else column.type.python_type
        if column.nullable:
            python_type = python_type | None
        required = not column.nullable and column.default is None
        create[column.name] = (python_type, ... if required else None)
        patch[column.name] = (python_type, None)
    for name, kind in extra.items():
        create[name], patch[name] = (kind, None), (kind, None)
    config = ConfigDict(extra="forbid")
    name = model.__name__
    return (create_model(f"{name}Create", __config__=config, **create),
            create_model(f"{name}Patch", __config__=config, **patch))


def crud_router(
    path: str,
    model: type,
    *,
    extra: dict[str, Any] | None = None,
    view: Callable[[Session, Any], dict[str, Any]] | None = None,
    apply: Callable[[Session, Any, dict[str, Any]], None] | None = None,
    order: tuple[str, ...] = ("code",),
) -> APIRouter:
    router = APIRouter(prefix=f"/{path}", tags=[path])
    create_schema, patch_schema = _schemas(model, extra or {})
    columns = model.__table__.columns  # type: ignore[attr-defined]
    searchable = [getattr(model, c.name) for c in columns if isinstance(c.type, String)]
    default_order = [getattr(model, c) for c in order if c in columns]

    def render(db: Session, obj: Any) -> dict[str, Any]:
        return serialize(obj) | (view(db, obj) if view else {})

    def fetch(db: Session, item_id: str) -> Any:
        obj = db.get(model, item_id)
        if not obj:
            raise NotFoundError("Élément introuvable.")
        return obj

    def assign(db: Session, obj: Any, values: dict[str, Any]) -> None:
        extras = {k: values.pop(k) for k in list(values) if extra and k in extra}
        for key, value in values.items():
            if value is None and not columns[key].nullable:
                raise AppError(f"Le champ « {key} » ne peut pas être vide.")
            setattr(obj, key, value)
        if apply:
            apply(db, obj, extras)

    @router.get("")
    def list_items(request: Request, db: DB, _: CurrentUser, page: int = Query(1, ge=1),
                   size: int = Query(1000, ge=1, le=5000), sort: str | None = None, q: str | None = None) -> dict[str, Any]:
        query: Select[Any] = select(model)
        for key, value in request.query_params.items():
            if key in columns and key not in ("page", "size", "sort", "q"):
                query = query.where(getattr(model, key) == value)
        if q and searchable:
            query = query.where(or_(*[c.ilike(f"%{q}%") for c in searchable]))
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        ordering = default_order
        if sort:
            ordering = [getattr(model, f.lstrip("-")).desc() if f.startswith("-") else getattr(model, f)
                        for f in sort.split(",") if f.lstrip("-") in columns]
        items = db.scalars(query.order_by(*ordering, model.id).offset((page - 1) * size).limit(size)).unique()  # type: ignore[attr-defined]
        return {"items": [render(db, o) for o in items], "total": total, "page": page, "size": size}

    @router.post("", status_code=201)
    def create_item(body: create_schema, db: DB, user: Admin) -> dict[str, Any]:  # type: ignore[valid-type]
        values = body.model_dump(exclude_unset=True)  # type: ignore[attr-defined]
        obj = model()
        with db.no_autoflush:
            db.add(obj)
            assign(db, obj, values)
        db.flush()
        db.refresh(obj)
        audit.log(db, user, path, "CREATE", obj.id, after=serialize(obj))
        bump_revision(db)
        db.commit()
        return render(db, obj)

    @router.get("/{item_id}")
    def read_item(item_id: str, db: DB, _: CurrentUser) -> dict[str, Any]:
        return render(db, fetch(db, item_id))

    @router.patch("/{item_id}")
    def update_item(item_id: str, body: patch_schema, db: DB, user: Admin) -> dict[str, Any]:  # type: ignore[valid-type]
        obj = fetch(db, item_id)
        before = serialize(obj)
        assign(db, obj, body.model_dump(exclude_unset=True))  # type: ignore[attr-defined]
        db.flush()
        audit.log(db, user, path, "UPDATE", obj.id, before=before, after=serialize(obj))
        bump_revision(db)
        db.commit()
        db.refresh(obj)
        return render(db, obj)

    @router.delete("/{item_id}", status_code=204)
    def delete_item(item_id: str, db: DB, user: Admin) -> None:
        obj = fetch(db, item_id)
        _guard_published(db, obj)
        before = serialize(obj)
        db.delete(obj)
        db.flush()
        audit.log(db, user, path, "DELETE", item_id, before=before)
        bump_revision(db)
        db.commit()

    return router


def _guard_published(db: Session, obj: Any) -> None:
    """A teacher, room, module or requirement used by a published version cannot be deleted."""
    published = (select(m.Assignment.id).join(m.TimetableVersion, m.TimetableVersion.id == m.Assignment.version_id)
                 .join(m.Session, m.Session.id == m.Assignment.session_id)
                 .where(m.TimetableVersion.status == "PUBLISHED"))
    requirement_ids = select(m.SessionRequirement.id)
    query = None
    if isinstance(obj, m.Room):
        query = published.where(m.Assignment.room_id == obj.id)
    elif isinstance(obj, m.Teacher):
        query = published.join(m.RequirementTeacher,
                               m.RequirementTeacher.requirement_id == m.Session.requirement_id).where(
            m.RequirementTeacher.teacher_id == obj.id)
    elif isinstance(obj, m.Module):
        query = published.where(m.Session.requirement_id.in_(requirement_ids.where(
            m.SessionRequirement.module_id == obj.id)))
    elif isinstance(obj, m.SessionRequirement):
        query = published.where(m.Session.requirement_id == obj.id)
    elif isinstance(obj, m.Promotion):
        query = published.where(m.Session.requirement_id.in_(
            requirement_ids.join(m.Module).where(m.Module.promotion_id == obj.id)))
    if query is not None and db.scalar(query.limit(1)):
        hint = " Désactivez-le plutôt (champ « active »)." if hasattr(obj, "active") else ""
        raise ConflictError("Suppression refusée : élément utilisé par une version publiée." + hint)
