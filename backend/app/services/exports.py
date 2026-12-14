"""Produce export files under ``var/exports/<id>/``."""

import json
import re
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

from sqlalchemy.orm import Session

from app import models as m
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.db.base import FSAT_ID
from app.exporters import document, excel, pdf
from app.importers.common import strip_accents

FORMATS = ("PDF", "XLSX")
ALL_SCOPES = (*document.SCOPES, "POLE_TABLE", "QUALITY_REPORT")


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", strip_accents(name)).strip("_") or "export"


def _pages(ctx: document.Context, scope: str, ids: list[str] | None) -> list[document.Page]:
    if scope == "QUALITY_REPORT":
        return document.quality_pages(ctx)
    builder = document.SCOPES[scope]
    pages: list[document.Page] = builder(ctx, None if scope == "ALL_PROMOTIONS" else ids)
    return pages


def build(db: Session, version: m.TimetableVersion, fmt: str, scope: str, ids: list[str] | None,
          zipped: bool) -> tuple[str, bytes]:
    """Return (file name, content)."""
    if fmt not in FORMATS or scope not in ALL_SCOPES:
        raise AppError("Format ou périmètre d'export inconnu.")
    ctx = document.load_context(db, version)
    extension = fmt.lower()
    suffix = f"{ctx.year}_v{ctx.number}.{extension}"
    if scope == "POLE_TABLE":
        if fmt != "XLSX":
            raise AppError("Le tableau du pôle n'est disponible qu'au format Excel.")
        return f"Tableau_pole_{suffix}", excel.pole_table_bytes(ctx)
    pages = _pages(ctx, scope, ids)
    if not pages:
        raise AppError("Rien à exporter pour ce périmètre.")
    establishment = db.get(m.Establishment, FSAT_ID)
    logo = establishment.logo_path if establishment else None

    def render(subset: list[document.Page], toc: bool) -> bytes:
        if fmt == "XLSX":
            return excel.workbook_bytes(subset, ctx)
        return pdf.html_to_pdf(pdf.render_html(subset, ctx, toc, logo))

    def name_for(page: document.Page) -> str:
        return _safe(f"EDT_{page.name}_{suffix}")

    if zipped:
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for page in pages:
                archive.writestr(name_for(page), render([page], False))
        return _safe(f"EDT_{scope}_{ctx.year}_v{ctx.number}.zip"), buffer.getvalue()
    if len(pages) == 1:
        return name_for(pages[0]), render(pages, False)
    return _safe(f"EDT_{scope}_{suffix}"), render(pages, scope == "ALL_PROMOTIONS")


def _folder() -> Path:
    path = get_settings().var_dir / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def create(db: Session, version: m.TimetableVersion, fmt: str, scope: str, ids: list[str] | None,
           zipped: bool) -> dict[str, str]:
    name, content = build(db, version, fmt, scope, ids, zipped)
    export_id = str(uuid.uuid4())
    target = _folder() / export_id
    target.mkdir()
    (target / "file").write_bytes(content)
    meta = {"id": export_id, "status": "SUCCEEDED", "filename": name}
    (target / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return meta


def lookup(export_id: str) -> tuple[dict[str, str], Path]:
    try:
        folder = _folder() / str(uuid.UUID(export_id))
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise NotFoundError("Export introuvable.") from None
    return meta, folder / "file"
