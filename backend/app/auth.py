"""JWT sessions, the current_user dependency, Google ID-token verification and demo login."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.errors import AppError
from backend.app.models import User

bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def create_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {"sub": str(user.id), "iat": now, "exp": now + timedelta(minutes=s.JWT_EXPIRE_MINUTES)}
    return jwt.encode(payload, s.JWT_SECRET, algorithm=ALGORITHM)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 session: Session = Depends(get_session)) -> User:
    """Every private route depends on this; routers then filter rows by user.id."""
    if creds is None:
        raise AppError(401, "unauthorized", "Sign in first.")
    try:
        payload = jwt.decode(creds.credentials, get_settings().JWT_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError as e:
        raise AppError(401, "unauthorized", "Your session expired. Sign in again.") from e
    user = session.get(User, int(payload["sub"]))
    if user is None:
        raise AppError(401, "unauthorized", "Unknown user.")
    s = get_settings()
    if user.is_demo and not s.DEMO_LOGIN:
        raise AppError(401, "unauthorized", "Demo login is turned off. Sign in with Google.")
    if not user.is_demo and not s.email_allowed(user.email):  # 401 so the web app signs them out
        raise AppError(401, "not_invited", "This account is not on the invite list yet.")
    return user


def verify_google_id_token(token: str) -> dict:
    """Verify signature, expiry and audience (GOOGLE_CLIENT_ID). Tests monkeypatch this function."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    client_id = get_settings().GOOGLE_CLIENT_ID
    if not client_id:
        raise AppError(400, "google_disabled", "Google sign-in is not configured (GOOGLE_CLIENT_ID is empty).")
    try:
        info = id_token.verify_oauth2_token(token, google_requests.Request(), audience=client_id)
    except ValueError as e:
        raise AppError(401, "invalid_google_token", "Google sign-in failed. Try again.") from e
    if not info.get("email_verified", False):
        raise AppError(401, "email_not_verified", "Your Google email is not verified.")
    return info


def check_invited(email: str) -> None:
    """ALLOWED_EMAILS gate for Google sign-in (empty list = everyone)."""
    if not get_settings().email_allowed(email):
        raise AppError(403, "not_invited", "This account is not on the invite list yet.")


def upsert_google_user(session: Session, info: dict) -> User:
    user = session.scalar(select(User).where(User.google_sub == info["sub"]))
    if user is None:
        user = session.scalar(select(User).where(User.email == info["email"].lower()))
    if user is None:
        user = User(email=info["email"].lower(), display_name=info.get("name") or info["email"].split("@")[0],
                    auth_provider="google", google_sub=info["sub"], is_demo=False)
        session.add(user)
    else:
        user.google_sub = info["sub"]
    session.commit()
    return user
