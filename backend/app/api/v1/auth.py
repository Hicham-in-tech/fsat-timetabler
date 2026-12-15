import time
from collections import defaultdict
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Cookie, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import models as m
from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError, AuthError
from app.core.security import create_token, hash_password, read_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "fsat_refresh"
_failures: dict[str, list[float]] = defaultdict(list)


class TooManyAttempts(AppError):
    status = 429
    title = "Trop de tentatives"


class Credentials(BaseModel):
    email: str
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


def _user_view(user: m.User) -> dict[str, Any]:
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "roles": [r.code for r in user.roles]}


def _issue(response: Response, user: m.User) -> dict[str, Any]:
    settings = get_settings()
    refresh = create_token(user.id, "refresh", timedelta(days=settings.refresh_token_days))
    response.set_cookie(COOKIE, refresh, httponly=True, samesite="strict", secure=settings.app_env == "production",
                        max_age=settings.refresh_token_days * 86400, path="/api/v1/auth")
    access = create_token(user.id, "access", timedelta(minutes=settings.access_token_minutes))
    return {"access_token": access, "token_type": "bearer", "user": _user_view(user)}


@router.post("/login")
def login(body: Credentials, response: Response, db: DB) -> dict[str, Any]:
    email = body.email.strip().lower()
    recent = [t for t in _failures[email] if time.monotonic() - t < 300]
    if len(recent) >= 10:
        raise TooManyAttempts("Trop d'échecs de connexion. Réessayez dans quelques minutes.")
    user = db.scalar(select(m.User).where(m.User.email == email))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        _failures[email] = [*recent, time.monotonic()]
        raise AuthError("Adresse e-mail ou mot de passe incorrect.")
    _failures.pop(email, None)
    return _issue(response, user)


@router.post("/refresh")
def refresh(response: Response, db: DB, fsat_refresh: str | None = Cookie(default=None)) -> dict[str, Any]:
    user_id = read_token(fsat_refresh, "refresh") if fsat_refresh else None
    user = db.get(m.User, user_id) if user_id else None
    if not user or not user.active:
        raise AuthError("Session expirée. Reconnectez-vous.")
    return _issue(response, user)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/api/v1/auth")


@router.get("/me")
def me(user: CurrentUser) -> dict[str, Any]:
    return _user_view(user)


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, user: CurrentUser, db: DB) -> None:
    if not verify_password(body.current_password, user.password_hash):
        raise AppError("Mot de passe actuel incorrect.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
