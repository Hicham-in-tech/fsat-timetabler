"""API fixtures: a temporary SQLite database, seeded with the real demo data, solver jobs run inline."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def _ok(response, status: int | None = None):
    assert response.status_code < 300 if status is None else response.status_code == status, response.text[:1500]
    return response


@pytest.fixture(scope="session")
def ok():
    return _ok


@pytest.fixture(scope="session")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    var = tmp_path_factory.mktemp("var")
    os.environ.update({
        "FSAT_DATABASE_URL": f"sqlite:///{(var / 'test.db').as_posix()}",
        "FSAT_VAR_DIR": str(var),
        "FSAT_JOB_EXECUTOR": "inline",
        "FSAT_APP_ENV": "test",
    })
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()
    from app.cli import seed_command
    from app.main import app

    seed_command(True)
    with TestClient(app) as client:
        token = _ok(client.post("/api/v1/auth/login",
                                json={"email": "admin@fsat.ma", "password": "admin123!"})).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        yield client
    reset_engine()


@pytest.fixture(scope="session")
def term_id(api: TestClient) -> str:
    return api.get("/api/v1/terms").json()["items"][0]["id"]


@pytest.fixture(scope="session")
def generated(api: TestClient, term_id: str) -> str:
    """A version generated once from the real data."""
    job = _ok(api.post("/api/v1/solver/jobs", json={"term_id": term_id, "time_limit_s": 20})).json()["job_id"]
    result = _ok(api.get(f"/api/v1/solver/jobs/{job}")).json()
    assert result["status"] == "SUCCEEDED", result
    return result["version_id"]


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"
