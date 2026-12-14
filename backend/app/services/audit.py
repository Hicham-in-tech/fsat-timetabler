from typing import Any

from sqlalchemy.orm import Session

from app import models as m


def log(
    db: Session,
    user: m.User | None,
    entity: str,
    action: str,
    entity_id: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    db.add(m.AuditLog(user_id=user.id if user else None, user_email=user.email if user else None, entity=entity,
                      entity_id=entity_id, action=action, before=before, after=after))
