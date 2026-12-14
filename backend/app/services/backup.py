"""Full export and restore of the database as a ``.fsat.json`` document (ENF-8)."""

import base64
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, LargeBinary
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import Base, UTCDateTime

FORMAT = "fsat-backup/1"


def _encode(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, bytes):
        return base64.b64encode(value).decode()
    return value


def dump(db: Session) -> dict[str, Any]:
    tables = {
        table.name: [{k: _encode(v) for k, v in row._mapping.items()} for row in db.execute(table.select())]
        for table in Base.metadata.sorted_tables
    }
    return {"format": FORMAT, "tables": tables}


def restore(db: Session, document: dict[str, Any]) -> dict[str, int]:
    """Replace the whole database content; the caller commits (all or nothing)."""
    if document.get("format") != FORMAT or not isinstance(document.get("tables"), dict):
        raise AppError("Ce fichier n'est pas une sauvegarde FSAT Timetabler.")
    tables = Base.metadata.sorted_tables
    for table in reversed(tables):
        db.execute(table.delete())
    counts = {}
    for table in tables:
        rows = []
        for raw in document["tables"].get(table.name, []):
            row = {}
            for column in table.columns:
                if column.name not in raw:
                    continue
                value = raw[column.name]
                if value is not None and isinstance(column.type, DateTime | UTCDateTime):
                    value = datetime.fromisoformat(value)
                elif value is not None and isinstance(column.type, Date):
                    value = date.fromisoformat(value)
                elif value is not None and isinstance(column.type, LargeBinary):
                    value = base64.b64decode(value)
                row[column.name] = value
            rows.append(row)
        if rows:
            # Self-referencing version parents may come later in the list: set them afterwards.
            parents = {}
            if table.name == "timetable_version":
                for row in rows:
                    if row.get("parent_version_id"):
                        parents[row["id"]] = row.pop("parent_version_id")
                    row.setdefault("parent_version_id", None)
            db.execute(table.insert(), rows)
            for row_id, parent in parents.items():
                db.execute(table.update().where(table.c.id == row_id).values(parent_version_id=parent))
        counts[table.name] = len(rows)
    return counts
