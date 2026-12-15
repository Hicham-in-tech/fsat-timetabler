"""Import wizard: upload -> analyse -> issues -> diff -> commit. Nothing is written before commit."""

from typing import Any, Literal

from fastapi import APIRouter, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.deps import DB, Admin
from app.core.errors import AppError, ConflictError, NotFoundError
from app.importers import excel_template as xl
from app.importers import observed, pole_dashboard
from app.importers.common import Issue
from app.importers.template_spec import blank_template
from app.services import audit, versions
from app.services.cache import bump_revision
from app.services.expander import expand_sessions

router = APIRouter(prefix="/imports", tags=["imports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_SIZE = 15 * 1024 * 1024
Kind = Literal["TEMPLATE", "POLE_DASHBOARD", "OBSERVED_TIMETABLE"]


class Commit(BaseModel):
    mode: Literal["MERGE", "REPLACE"] = "MERGE"


def _default_term(db: Session, term_id: str | None) -> str | None:
    return term_id or db.scalar(select(m.Term.id).order_by(m.Term.created_at.desc()))


def _analyse(
    db: Session, kind: str, content: bytes, filename: str, term_id: str | None
) -> tuple[list[Issue], dict[str, Any], Any, str | None]:
    """Return (issues, preview diff, payload for commit)."""
    if kind == "TEMPLATE":
        tables, issues = xl.read_file(content, filename)
        parameters = {str(v.get("cle")): str(v.get("valeur") or "") for _, v in tables.get("Parametres", [])}
        if parameters.get("annee"):
            parity = "EVEN" if parameters.get("semestre_parite", "").upper() == "PAIR" else "ODD"
            term_id = db.scalar(select(m.Term.id).join(m.AcademicYear).where(
                m.AcademicYear.code == parameters["annee"], m.Term.parity == parity))
        data, more = xl.validate(tables, xl.known_codes(db, term_id))
        issues += more
        diff = xl.diff(db, data, term_id) if tables else {}
        return issues, diff, data, term_id
    if kind == "POLE_DASHBOARD":
        rooms, occupations, issues = pole_dashboard.parse(content, filename)
        if not term_id:
            issues.append(Issue("Pôle", None, None, "ERROR", "Importez d'abord les données (aucun semestre)."))
        known = set(db.scalars(select(m.Room.code)))
        for code in sorted(set(rooms) - known):
            issues.append(Issue("Pôle", None, code, "WARNING", f"Salle inconnue « {rooms[code].name} » : elle sera créée."))
        external = sum(o.owner != "FSAT" for o in occupations)
        diff = {"Salles": {"created": len(set(rooms) - known), "updated": 0, "absent": 0},
                "Réservations externes": {"created": external, "updated": 0, "absent": 0}}
        return issues, diff, (rooms, occupations), term_id
    rows, issues = observed.parse(content)
    if not term_id:
        issues.append(Issue("Emploi du temps", None, None, "ERROR", "Importez d'abord les données (aucun semestre)."))
    return issues, {"Lignes observées": {"created": len(rows), "updated": 0, "absent": 0}}, rows, term_id


def _view(batch: m.ImportBatch) -> dict[str, Any]:
    return {"id": batch.id, "kind": batch.kind, "filename": batch.filename, "status": batch.status,
            "term_id": batch.term_id, "stats": batch.stats, "created_at": batch.created_at.isoformat()}


def _batch(db: Session, batch_id: str) -> m.ImportBatch:
    batch = db.get(m.ImportBatch, batch_id)
    if not batch:
        raise NotFoundError("Import introuvable.")
    return batch


def _add_issues(db: Session, batch: m.ImportBatch, issues: list[Issue]) -> None:
    db.add_all(m.ImportIssue(batch_id=batch.id, sheet=i.sheet[:60], row=i.row, column=i.column, severity=i.severity,
                             message_fr=i.message_fr[:600], value=(i.value or "")[:300] or None,
                             suggestion=(i.suggestion or "")[:300] or None) for i in issues)


@router.get("/template")
def template(_: Admin) -> Response:
    return Response(blank_template(), media_type=XLSX, headers={
        "Content-Disposition": 'attachment; filename="FSAT_import_modele_vierge.xlsx"'})


@router.post("", status_code=201)
def upload(db: DB, user: Admin, file: UploadFile, kind: Kind = Form("TEMPLATE"),
           term_id: str | None = Form(None)) -> dict[str, Any]:
    content = file.file.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        raise AppError("Fichier trop volumineux (15 Mo maximum).")
    filename = (file.filename or "import.xlsx")[-300:]
    issues, diff, _, term = _analyse(db, kind, content, filename, _default_term(db, term_id))
    errors = sum(i.severity == "ERROR" for i in issues)
    batch = m.ImportBatch(kind=kind, filename=filename, content=content, term_id=term,
                          status="INVALID" if errors else "READY",
                          stats={"errors": errors, "warnings": len(issues) - errors, "diff": diff})
    db.add(batch)
    db.flush()
    _add_issues(db, batch, issues)
    db.commit()
    return _view(batch)


@router.get("/{batch_id}")
def read(batch_id: str, db: DB, _: Admin) -> dict[str, Any]:
    return _view(_batch(db, batch_id))


@router.get("/{batch_id}/issues")
def issues_of(batch_id: str, db: DB, _: Admin) -> list[dict[str, Any]]:
    _batch(db, batch_id)
    query = select(m.ImportIssue).where(m.ImportIssue.batch_id == batch_id).order_by(
        m.ImportIssue.severity, m.ImportIssue.sheet, m.ImportIssue.row)
    return [{"sheet": i.sheet, "row": i.row, "column": i.column, "severity": i.severity, "message_fr": i.message_fr,
             "value": i.value, "suggestion": i.suggestion} for i in db.scalars(query)]


@router.get("/{batch_id}/diff")
def diff_of(batch_id: str, db: DB, _: Admin) -> dict[str, Any]:
    return dict(_batch(db, batch_id).stats.get("diff", {}))


@router.post("/{batch_id}/commit")
def commit(batch_id: str, body: Commit, db: DB, user: Admin) -> dict[str, Any]:
    batch = _batch(db, batch_id)
    if batch.status != "READY":
        raise ConflictError("Cet import ne peut pas être validé (erreurs bloquantes, déjà validé ou abandonné).")
    # Re-analyse against the current database: it may have changed since the upload.
    issues, _, payload, term_id = _analyse(db, batch.kind, batch.content, batch.filename, batch.term_id)
    if any(i.severity == "ERROR" for i in issues):
        raise ConflictError("Les données ont changé depuis l'analyse : déposez à nouveau le fichier.")
    result: dict[str, Any] = {}
    if batch.kind == "TEMPLATE":
        if body.mode == "REPLACE":
            published = db.scalar(select(m.TimetableVersion.id).where(
                m.TimetableVersion.term_id == term_id, m.TimetableVersion.status == "PUBLISHED"))
            if published:
                raise ConflictError("Mode remplacement refusé : ce semestre a une version publiée.")
        term_id = xl.commit(db, payload, body.mode)
        result["sessions"] = expand_sessions(db, term_id)
        result["locked"] = xl.apply_locks(db, payload, term_id)
    elif batch.kind == "POLE_DASHBOARD":
        assert term_id
        result = pole_dashboard.commit(db, term_id, *payload)
    else:
        assert term_id
        version, more = observed.commit(db, term_id, payload, f"Import — {batch.filename}"[:200])
        version.created_by = user.email
        bump_revision(db)
        _add_issues(db, batch, more)
        report = versions.refresh_summary(db, version)
        result = {"version_id": version.id, "warnings": len(more), "hard_violations": report.hard_count}
    batch.status, batch.term_id = "COMMITTED", term_id
    batch.stats = {**batch.stats, "result": result}
    audit.log(db, user, "import_batch", "COMMIT", batch.id, after={"kind": batch.kind, "mode": body.mode, **result})
    bump_revision(db)
    db.commit()
    return _view(batch)


@router.delete("/{batch_id}", status_code=204)
def cancel(batch_id: str, db: DB, _: Admin) -> None:
    batch = _batch(db, batch_id)
    if batch.status != "COMMITTED":
        batch.status = "CANCELLED"
        db.commit()
