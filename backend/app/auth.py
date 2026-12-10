"""JWT sessions, the current_user dependency, Google ID-token verification, email + password, and demo login."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.observability import bind
from backend.app.schemas import UserOut

bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"
MAX_DB_ID = 2**31  # ids are 32-bit integers on Postgres


def create_token(user: User) -> str:
    """A signed JWT (HS256) whose subject is the user id; lifetime is JWT_EXPIRE_MINUTES."""
    s = get_settings()
    now = datetime.now(UTC)
    payload = {"sub": str(user.id), "iat": now, "exp": now + timedelta(minutes=s.JWT_EXPIRE_MINUTES)}
    return jwt.encode(payload, s.JWT_SECRET, algorithm=ALGORITHM)


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 session: Session = Depends(get_session)) -> User:
    """Every private route depends on this; routers then filter rows by user.id."""
    if creds is None:
        raise AppError(401, "unauthorized", "Sign in first.")
    try:
        payload = jwt.decode(creds.credentials, get_settings().JWT_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError as e:
        raise AppError(401, "unauthorized", "Your session expired. Sign in again.") from e
    try:  # signed with our secret but malformed (no "sub", not a number, past the id column): still just a 401
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as e:
        raise AppError(401, "unauthorized", "Unknown user.") from e
    user = session.get(User, user_id) if 0 < user_id < MAX_DB_ID else None
    if user is None:
        raise AppError(401, "unauthorized", "Unknown user.")
    # A token older than its account was issued to an earlier user with the same id (SQLite reuses the ids of
    # deleted rows, e.g. expired demo guests). 1 s of slack: "iat" is whole seconds, created_at is not.
    if payload.get("iat", 0) < user.created_at.timestamp() - 1:
        raise AppError(401, "unauthorized", "Your session expired. Sign in again.")
    s = get_settings()
    if user.is_demo and not s.DEMO_LOGIN:
        raise AppError(401, "unauthorized", "Demo login is turned off. Sign in with Google.")
    if user.auth_provider == "password" and not s.PASSWORD_LOGIN:
        raise AppError(401, "unauthorized", "Email sign-in is turned off on this server.")
    if not user.is_demo and not s.email_allowed(user.email):  # 401 so the web app signs them out
        raise AppError(401, "not_invited", "This account is not on the invite list yet.")
    bind(user_id=user.id)  # every log line of this request names the user by id (never by email)
    from backend.app import guardrails  # here, not at the top: guardrails -> ratelimit -> auth

    guardrails.check_user_rate(user)
    guardrails.enforce_write_policy(request, user)
    return user


def is_admin(user: User) -> bool:
    """The one admin rule: the admin pages (Lab, Monitoring), their endpoints and `UserOut.is_admin` all use it.

    Decided on every request from ADMIN_EMAILS, never stored on the user: an account whose email is listed is an
    admin from its first sign-up or sign-in, on any database (a restored snapshot included), and dropping the email
    from the list takes the access away at the next request. With the list empty, DEV_MODE (local dev only) makes
    every signed-in user an admin; without DEV_MODE, nobody is.
    """
    s = get_settings()
    return s.is_admin_email(user.email) or (s.DEV_MODE and not s.admin_emails)


def user_out(user: User) -> UserOut:
    """The user as the API returns it, with `is_admin` decided now (never read from a stored column)."""
    return UserOut.model_validate(user).model_copy(update={"is_admin": is_admin(user)})


def admin_user(user: User = Depends(current_user)) -> User:
    """Route dependency for the admin endpoints (/v1/admin/*, /v1/evals/*): `is_admin` or an error.

    DEV_MODE off: 404 for non-admins, as if the pages did not exist, because for users they do not.
    DEV_MODE on: 403 "Admins only." (the list is set and this email is not on it).
    """
    if not is_admin(user):
        if not get_settings().DEV_MODE:
            raise AppError(404, "not_found", "Not found.")
        raise AppError(403, "forbidden", "Admins only.")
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
    """Find the user by Google subject, else by email, else create one. Commits."""
    user = session.scalar(select(User).where(User.google_sub == info["sub"]))
    if user is None:
        user = session.scalar(select(User).where(User.email == info["email"].lower()))
    if user is None:
        user = User(email=info["email"].lower(), display_name=info.get("name") or info["email"].split("@")[0],
                    auth_provider="google", google_sub=info["sub"], is_demo=False)
        session.add(user)
    else:
        user.google_sub = info["sub"]
        # Google just proved who owns this address; nobody did when a password was set for it. Drop the password
        # so whoever registered the address first cannot sign in to the owner's account (pre-hijacking).
        if user.password_hash:
            user.password_hash = None
            user.auth_provider = "google"
    session.commit()
    return user


# ---------------------------------------------------------------------------------------- email + password
# scrypt from the standard library: memory-hard, salted per password, no extra dependency. Stored as
# "scrypt$n$r$p$salt$hash" (base64) so the cost can be raised later without breaking old hashes.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(password: str) -> str:
    """scrypt hash in the self-describing \"scrypt$n$r$p$salt$hash\" format, with a fresh random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check against a stored hash, using the cost parameters stored in it. False if malformed."""
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Checked when the email is unknown, so a wrong email takes as long as a wrong password."""
    return hash_password(secrets.token_hex(16))


def check_password_login_enabled() -> None:
    """403 unless PASSWORD_LOGIN is on."""
    if not get_settings().PASSWORD_LOGIN:
        raise AppError(403, "password_disabled", "Email sign-in is turned off on this server.")


def register_password_user(session: Session, email: str, password: str, display_name: str) -> User:
    """Create a password account (invite list checked, 409 if the email exists). Commits."""
    email = email.strip().lower()
    check_invited(email)
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise AppError(409, "email_taken", "An account with this email already exists. Sign in instead.")
    user = User(email=email, display_name=display_name.strip() or email.split("@")[0], auth_provider="password",
                password_hash=hash_password(password), is_demo=False)
    session.add(user)
    session.commit()
    return user


def authenticate_password(session: Session, email: str, password: str) -> User | None:
    """The user when the email has a password account and the password matches; None otherwise (same timing)."""
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    stored = user.password_hash if user is not None and user.password_hash else None
    ok = verify_password(password, stored or _dummy_hash())
    return user if ok and stored else None
