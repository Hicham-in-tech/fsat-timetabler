"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1 import auth, constraints, imports, misc, reference, solver, versions
from app.core.config import get_settings
from app.core.errors import NotFoundError, install_error_handlers
from app.core.logging import configure_logging
from app.services import jobs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    jobs.fail_stale_jobs()
    yield
    jobs.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.check_production()
    configure_logging()
    app = FastAPI(title="FSAT Timetabler", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])
    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    # versions before reference so that fixed paths win over "/{item_id}" ones.
    for module in (auth, versions, solver, imports, constraints, misc, reference):
        api.include_router(module.router)
    app.include_router(api)

    dist = settings.frontend_dist
    if dist.is_dir():  # production / desktop: serve the built single-page app
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise NotFoundError("Ressource introuvable.")
            target = (dist / path).resolve()
            inside = target.is_relative_to(dist.resolve()) and target.is_file()
            return FileResponse(target if inside else dist / "index.html")

    return app


app = create_app()
