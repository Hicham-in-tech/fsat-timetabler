"""Solver jobs and their live progress (server-sent events)."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import models as m
from app.api.deps import DB, Admin, CurrentUser
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.session import get_sessionmaker
from app.services import audit, jobs
from app.services.profiles import get_profile

router = APIRouter(prefix="/solver/jobs", tags=["solver"])


class JobIn(BaseModel):
    kind: Literal["GENERATE", "REOPTIMIZE", "DIAGNOSE"] = "GENERATE"
    term_id: str
    profile_id: str | None = None
    promotion_ids: list[str] | None = None
    base_version_id: str | None = None
    time_limit_s: int | None = Field(None, ge=5, le=3600)
    lock_pinned: bool = True
    name: str | None = Field(None, max_length=200)


def _view(job: m.SolverJob) -> dict[str, Any]:
    return {"id": job.id, "kind": job.kind, "status": job.status, "term_id": job.term_id,
            "version_id": job.version_id, "profile_id": job.profile_id, "progress": job.progress,
            "result_summary": job.result_summary, "request": job.request,
            "created_at": job.created_at.isoformat(),
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "finished_at": job.finished_at.isoformat() if job.finished_at else None}


def _job(db: DB, job_id: str) -> m.SolverJob:
    job = db.get(m.SolverJob, job_id)
    if not job:
        raise NotFoundError("Job introuvable.")
    return job


@router.post("", status_code=202)
def create_job(body: JobIn, db: DB, user: Admin) -> dict[str, str]:
    if not db.get(m.Term, body.term_id):
        raise NotFoundError("Semestre introuvable.")
    if body.kind == "REOPTIMIZE" and not body.base_version_id:
        raise AppError("La ré-optimisation part d'une version existante.")
    if body.base_version_id:
        base = db.get(m.TimetableVersion, body.base_version_id)
        if not base or base.term_id != body.term_id:
            raise AppError("La version de départ n'appartient pas à ce semestre.")
    if not db.scalar(select(m.Session.id).where(m.Session.term_id == body.term_id).limit(1)):
        raise AppError("Aucune séance à planifier : importez les données puis générez les séances.")
    if db.scalar(select(m.SolverJob.id).where(m.SolverJob.status.in_(("QUEUED", "RUNNING"))).limit(1)):
        raise ConflictError("Une génération est déjà en cours.")
    profile = get_profile(db, body.profile_id)
    job = m.SolverJob(term_id=body.term_id, profile_id=profile.id, kind=body.kind,
                      request={**body.model_dump(exclude={"term_id", "profile_id", "kind"}), "user_email": user.email})
    db.add(job)
    db.flush()
    audit.log(db, user, "solver_job", "START", job.id, after={"kind": body.kind})
    db.commit()
    jobs.submit(job.id)
    return {"job_id": job.id}


@router.get("")
def list_jobs(db: DB, _: CurrentUser, term_id: str | None = None) -> list[dict[str, Any]]:
    query = select(m.SolverJob).order_by(m.SolverJob.created_at.desc()).limit(30)
    if term_id:
        query = query.where(m.SolverJob.term_id == term_id)
    return [_view(j) for j in db.scalars(query)]


@router.get("/{job_id}")
def read_job(job_id: str, db: DB, _: CurrentUser) -> dict[str, Any]:
    return _view(_job(db, job_id))


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, db: DB, user: Admin) -> dict[str, Any]:
    job = _job(db, job_id)
    if job.status not in jobs.FINISHED:
        job.cancel_requested = True
        audit.log(db, user, "solver_job", "CANCEL", job.id)
        db.commit()
    return _view(job)


def _event(name: str, data: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _poll(job_id: str) -> tuple[str, dict[str, Any], dict[str, Any], str | None]:
    with get_sessionmaker()() as db:
        job = db.get(m.SolverJob, job_id)
        assert job
        return job.status, job.progress, job.result_summary, job.version_id


async def _stream(job_id: str) -> AsyncIterator[str]:
    last = None
    while True:
        status, progress, summary, version_id = await asyncio.to_thread(_poll, job_id)
        if progress and progress != last:
            last = progress
            yield _event("progress", progress)
        if status == "INFEASIBLE":
            yield _event("infeasible", summary)
            return
        if status in jobs.FINISHED:
            yield _event("done", {"status": status, "version_id": version_id, **summary})
            return
        yield ": keep-alive\n\n"
        await asyncio.sleep(0.5)


@router.get("/{job_id}/events")
def events(job_id: str, db: DB, _: CurrentUser) -> StreamingResponse:
    _job(db, job_id)
    return StreamingResponse(_stream(job_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
