"""Exports, dashboard, audit log, backup/restore."""

import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.core.errors import AppError, NotFoundError
from app.services import audit, backup, cache, dashboard, exports, versions

router = APIRouter()
MAX_BACKUP = 200 * 1024 * 1024


class ExportIn(BaseModel):
    version_id: str
    format: Literal["PDF", "XLSX"]
    scope: Literal["PROMOTION", "ALL_PROMOTIONS", "TEACHER", "ROOM", "POLE_TABLE", "CALENDAR", "QUALITY_REPORT"]
    ids: list[str] | None = None
    zip: bool = False


@router.post("/exports", status_code=202, tags=["exports"])
def create_export(body: ExportIn, db: DB, user: Admin) -> dict[str, str]:
    version = versions.get_version(db, body.version_id)
    meta = exports.create(db, version, body.format, body.scope, body.ids, body.zip)
    audit.log(db, user, "export", "CREATE", meta["id"], after=body.model_dump())
    db.commit()
    return {"export_id": meta["id"]}


@router.get("/exports/{export_id}", tags=["exports"])
def read_export(export_id: str, _: CurrentUser) -> dict[str, str]:
    return exports.lookup(export_id)[0]


@router.get("/exports/{export_id}/download", tags=["exports"])
def download(export_id: str, _: CurrentUser) -> FileResponse:
    meta, path = exports.lookup(export_id)
    return FileResponse(path, filename=meta["filename"])


@router.get("/dashboard", tags=["dashboard"])
def get_dashboard(db: DB, _: CurrentUser, version_id: str | None = None) -> dict[str, Any]:
    version: m.TimetableVersion | None
    if version_id:
        version = versions.get_version(db, version_id)
    else:
        newest = m.TimetableVersion.created_at.desc()
        version = db.scalars(select(m.TimetableVersion).where(m.TimetableVersion.status == "PUBLISHED")
                             .order_by(newest)).first() or db.scalars(select(m.TimetableVersion).order_by(newest)).first()
    if not version:
        raise NotFoundError("Aucun emploi du temps. Lancez une génération.")
    return dashboard.dashboard(db, version)


@router.get("/audit", tags=["audit"])
def audit_log(db: DB, _: Admin, entity: str | None = None, from_: datetime | None = None,
              to: datetime | None = None, page: int = 1, size: int = 100) -> list[dict[str, Any]]:
    query = select(m.AuditLog).order_by(m.AuditLog.at.desc())
    if entity:
        query = query.where(m.AuditLog.entity == entity)
    if from_:
        query = query.where(m.AuditLog.at >= from_)
    if to:
        query = query.where(m.AuditLog.at <= to)
    rows = db.scalars(query.offset((max(page, 1) - 1) * size).limit(min(size, 500)))
    return [{"id": a.id, "at": a.at.isoformat(), "user": a.user_email, "entity": a.entity, "entity_id": a.entity_id,
             "action": a.action, "before": a.before, "after": a.after} for a in rows]


@router.get("/backup", tags=["backup"])
def get_backup(db: DB, _: Admin) -> Response:
    content = json.dumps(backup.dump(db), ensure_ascii=False).encode()
    name = f"sauvegarde_{datetime.now():%Y%m%d_%H%M}.fsat.json"
    return Response(content, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/restore", tags=["backup"])
def restore(file: UploadFile, db: DB, user: Admin) -> dict[str, Any]:
    content = file.file.read(MAX_BACKUP + 1)
    if len(content) > MAX_BACKUP:
        raise AppError("Sauvegarde trop volumineuse.")
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise AppError("Ce fichier n'est pas une sauvegarde FSAT Timetabler.") from exc
    actor = user.email
    db.expunge_all()
    counts = backup.restore(db, document)
    db.add(m.AuditLog(user_email=actor, entity="database", action="RESTORE", after={"tables": len(counts)}))
    cache.bump_revision(db)
    db.commit()
    cache.clear()
    return {"restored": counts}
