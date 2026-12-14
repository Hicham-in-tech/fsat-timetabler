"""Cache of built problems, invalidated by a data revision stored in the database.

Building a ``Problem`` takes a few hundred milliseconds; move validation must answer in < 150 ms.
"""

import threading

from sqlalchemy.orm import Session

from app import models as m
from app.db.base import FSAT_ID, new_id
from app.domain.problem import Problem
from app.solver.problem_builder import build_problem

_cache: dict[tuple[str, str], Problem] = {}
_lock = threading.Lock()


def revision(db: Session) -> str:
    establishment = db.get(m.Establishment, FSAT_ID)
    return str((establishment.settings or {}).get("revision", "0")) if establishment else "0"


def bump_revision(db: Session) -> None:
    """Call on every change of reference data."""
    establishment = db.get(m.Establishment, FSAT_ID)
    if establishment:
        establishment.settings = {**(establishment.settings or {}), "revision": new_id()}


def get_problem(db: Session, term_id: str) -> Problem:
    key = (term_id, revision(db))
    with _lock:
        problem = _cache.get(key)
    if problem is None:
        problem = build_problem(db, term_id)
        with _lock:
            for stale in [k for k in _cache if k[0] == term_id]:
                del _cache[stale]
            _cache[key] = problem
    return problem


def clear() -> None:
    with _lock:
        _cache.clear()
