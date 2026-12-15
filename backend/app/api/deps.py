from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models as m
from app.core.errors import AppError, AuthError
from app.core.security import read_token
from app.db.session import get_db

_bearer = HTTPBearer(auto_error=False)
DB = Annotated[Session, Depends(get_db)]


def current_user(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> m.User:
    user_id = read_token(credentials.credentials, "access") if credentials else None
    user = db.get(m.User, user_id) if user_id else None
    if not user or not user.active:
        raise AuthError("Session expirée ou jeton invalide. Reconnectez-vous.")
    return user


class ForbiddenError(AppError):
    status = 403
    title = "Accès refusé"


def require_admin(user: Annotated[m.User, Depends(current_user)]) -> m.User:
    """Only SUPER_ADMIN is enabled in v1."""
    if not any(r.code == "SUPER_ADMIN" for r in user.roles):
        raise ForbiddenError("Réservé au super administrateur.")
    return user


Admin = Annotated[m.User, Depends(require_admin)]
CurrentUser = Annotated[m.User, Depends(current_user)]
