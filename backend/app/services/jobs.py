"""In-process solver jobs (ProcessPoolExecutor). Progress and cancellation go through ``solver_job``."""

import logging
import os
import threading
import traceback
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from app import models as m
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.domain.constraints.base import SOFT
from app.domain.constraints.registry import Setting
from app.domain.problem import Problem
from app.services import versions
from app.services.cache import get_problem
from app.services.profiles import constraint_set, get_profile, solver_options
from app.solver.diagnosis import diagnose
from app.solver.engine import Engine
from app.solver.prechecks import run_prechecks

logger = logging.getLogger("fsat.jobs")
FINISHED = ("SUCCEEDED", "INFEASIBLE", "FAILED", "CANCELLED")
_pool: ProcessPoolExecutor | None = None


def submit(job_id: str) -> None:
    global _pool
    if get_settings().job_executor == "inline":
        run_job(job_id)
        return
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1)
    _pool.submit(run_job, job_id)


def shutdown() -> None:
    global _pool
    if _pool:
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


def fail_stale_jobs() -> None:
    """Jobs left running by a previous server process can never finish."""
    with get_sessionmaker()() as db:
        db.execute(update(m.SolverJob).where(m.SolverJob.status.in_(("QUEUED", "RUNNING")))
                   .values(status="FAILED", log="Interrompu par un redémarrage du serveur."))
        db.commit()


def _update(job_id: str, **values: Any) -> None:
    with get_sessionmaker()() as db:
        db.execute(update(m.SolverJob).where(m.SolverJob.id == job_id).values(**values))
        db.commit()


def run_job(job_id: str) -> None:
    try:
        _run(job_id)
    except Exception:
        logger.exception("solver job %s failed", job_id)
        _update(job_id, status="FAILED", log=traceback.format_exc(), finished_at=datetime.now(UTC),
                result_summary={"message": "Erreur interne du solveur (voir le journal du job)."})


def _watch_cancel(job_id: str, engine: Engine, done: threading.Event) -> None:
    while not done.wait(0.5):
        with get_sessionmaker()() as db:
            if db.scalar(select(m.SolverJob.cancel_requested).where(m.SolverJob.id == job_id)):
                engine.request_stop()
                return


def _run(job_id: str) -> None:
    with get_sessionmaker()() as db:
        job = db.get(m.SolverJob, job_id)
        assert job
        if job.cancel_requested:
            job.status = "CANCELLED"
            db.commit()
            return
        job.status, job.started_at = "RUNNING", datetime.now(UTC)
        db.commit()
        request: dict[str, Any] = job.request
        profile = get_profile(db, job.profile_id)
        constraints = constraint_set(profile)
        options = solver_options(profile, request.get("time_limit_s"))
        options.num_workers = min(options.num_workers, os.cpu_count() or 4)
        problem = get_problem(db, job.term_id)

        base = {}
        if request.get("base_version_id"):
            base = versions.assignments_of(db, request["base_version_id"])
        base_placements = {sid: versions.placement(a) for sid, a in base.items() if sid in problem.sessions}
        locked = {sid: p for sid, p in base_placements.items()
                  if base[sid].locked and request.get("lock_pinned", True)}
        selected = set(request.get("promotion_ids") or [])
        if selected:
            outside = {sid for sid, s in problem.sessions.items() if not selected & set(s.promotion_ids)}
            locked |= {sid: p for sid, p in base_placements.items() if sid in outside}
            if not base_placements:
                problem = _restrict(problem, set(problem.sessions) - outside)
        reference = {}
        if job.kind == "REOPTIMIZE":
            reference = base_placements
            s14 = constraints.get("S14")
            constraints = constraints.with_overrides(S14=Setting(
                True, SOFT, s14.weight if s14 else 500, s14.params.model_dump() if s14 else {}))

        findings = [f.as_dict() for f in run_prechecks(problem, constraints)]

    if job.kind == "DIAGNOSE":
        core = [f.as_dict() for f in diagnose(problem, constraints, locked)]
        _update(job_id, status="INFEASIBLE" if core else "SUCCEEDED", finished_at=datetime.now(UTC),
                result_summary={"core": core, "findings": findings,
                                "message": "" if core else "Aucune incompatibilité détectée."})
        return

    engine = Engine(problem, constraints, options, locked, reference,
                    progress=lambda p: _update(job_id, progress=p))
    done = threading.Event()
    watcher = threading.Thread(target=_watch_cancel, args=(job_id, engine, done), daemon=True)
    watcher.start()
    try:
        blocking = [f for f in findings if f["severity"] == "ERROR"]
        result = None if blocking else engine.solve(hint=base_placements or None)
    finally:
        done.set()
        watcher.join(timeout=2)

    if result is None or result.status == "INFEASIBLE":
        core = [f.as_dict() for f in diagnose(problem, constraints, locked)]
        _update(job_id, status="INFEASIBLE", finished_at=datetime.now(UTC), result_summary={
            "core": core, "findings": findings, "message": "Aucun emploi du temps ne satisfait les contraintes dures."})
        return
    if not result.assignments:
        _update(job_id, status=result.status, finished_at=datetime.now(UTC),
                result_summary={"message": result.message, "findings": findings})
        return

    with get_sessionmaker()() as db:
        job = db.get(m.SolverJob, job_id)
        assert job
        name = request.get("name") or f"Génération du {datetime.now():%d/%m/%Y %H:%M}"
        version = m.TimetableVersion(term_id=job.term_id, name=name, status="DRAFT", profile_id=profile.id,
                                     parent_version_id=request.get("base_version_id"),
                                     created_by=request.get("user_email"))
        db.add(version)
        db.flush()
        for sid, p in result.assignments.items():
            db.add(m.Assignment(version_id=version.id, session_id=sid, day=p.day, slot_index=p.slot,
                                room_id=p.room_id, locked=sid in base and base[sid].locked, source="SOLVER"))
        report = versions.refresh_summary(db, version)
        job.version_id = version.id
        job.status = result.status
        job.finished_at = datetime.now(UTC)
        job.result_summary = {
            "version_id": version.id, "score": report.soft_penalty, "hard_violations": report.hard_count,
            "phase_a_score": result.phase_a_score, "lns_improvements": result.lns_improvements,
            "elapsed": round(result.elapsed, 1), "by_constraint": report.by_constraint(), "findings": findings}
        db.commit()


def _restrict(problem: Problem, keep: set[str]) -> Problem:
    from dataclasses import replace

    return replace(problem, sessions={sid: s for sid, s in problem.sessions.items() if sid in keep})
