"""Public-demo guardrails that are not about the LLM bill itself (that is ratelimit.py).

Every guard is switched by a setting that is off (0 / false) by default, so tests and local runs are unchanged;
infra/deploy/demo.env.example holds the values for the demo day.

- ip_guard: app-wide dependency. Refuses a request whose Content-Length is over MAX_REQUEST_BYTES (before any
  body is read) and counts requests per client address (RATE_LIMIT_IP_PER_MIN). /health is never counted.
- check_user_rate: RATE_LIMIT_USER_PER_MIN, called from auth.current_user once the token is verified.
- check_signup: caps on new guest / password accounts per address and in total.
- enforce_write_policy: DEMO_PERSONA_READONLY and DEMO_READONLY, called from auth.current_user.

Counters are in memory (see ratelimit.py). Admins are the emails in ADMIN_EMAILS, nobody else.
"""

from __future__ import annotations

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.ratelimit import DAY, check_window, client_ip

MINUTE = 60
UNCOUNTED_PATHS = {"/health"}


def ip_guard(request: Request) -> None:
    """App-wide dependency: oversized body first, then the per-address request rate."""
    s = get_settings()
    if s.MAX_REQUEST_BYTES > 0 and request.method in ("POST", "PUT", "PATCH"):
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        if declared > s.MAX_REQUEST_BYTES:
            raise AppError(413, "request_too_large",
                           f"That upload is too big for this demo (limit {s.MAX_REQUEST_BYTES // (1024 * 1024)} MiB).")
    if s.RATE_LIMIT_IP_PER_MIN > 0 and request.url.path not in UNCOUNTED_PATHS and request.method != "OPTIONS":
        ip = client_ip(request) or "unknown"
        check_window(f"req-ip:{ip}", s.RATE_LIMIT_IP_PER_MIN, MINUTE,
                     "Too many requests from this network. Wait a few seconds and try again.")


def check_user_rate(user: User) -> None:
    """429 once this signed-in user made RATE_LIMIT_USER_PER_MIN requests in the last minute."""
    limit = get_settings().RATE_LIMIT_USER_PER_MIN
    if limit > 0:
        check_window(f"req-user:{user.id}", limit, MINUTE, "You are going too fast. Wait a few seconds and try again.")


def check_signup(session: Session, request: Request) -> None:
    """Call before creating a guest or password account: 429 `signup_limit` past GUEST_SIGNUP_MAX_PER_IP new
    accounts from this address in 24 h, 503 `demo_full` while GUEST_SIGNUP_MAX_TOTAL such accounts exist."""
    s = get_settings()
    if s.GUEST_SIGNUP_MAX_TOTAL > 0:
        existing = session.scalar(select(func.count()).select_from(User).where(
            User.auth_provider.in_(("guest", "password")))) or 0
        if existing >= s.GUEST_SIGNUP_MAX_TOTAL:
            raise AppError(503, "demo_full", "The demo is full: all the guest places are taken. "
                           "Ask the presenter, or watch the screen.")
    if s.GUEST_SIGNUP_MAX_PER_IP > 0:
        check_window(f"signup-ip:{client_ip(request) or 'unknown'}", s.GUEST_SIGNUP_MAX_PER_IP, DAY,
                     "This network already created the most demo accounts it may. Use the one you have.")


# Writes a read-only persona may still do: they store nothing of the persona's.
PERSONA_WRITES_OK = ("/v1/agent/ask", "/v1/cv/redact-preview")
# Writes DEMO_READONLY keeps open: a user's own upload, checked jobs, assistant questions and preferences.
OWN_POSTS_OK = ("/v1/profile/cv", "/v1/analyze", "/v1/agent/ask", "/v1/cv/redact-preview", "/v1/preferences/")
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


def is_admin(user: User) -> bool:
    """Listed in ADMIN_EMAILS. (admin_user also lets everyone in under DEV_MODE; that is not used here.)"""
    return user.email.lower() in get_settings().admin_emails


def enforce_write_policy(request: Request, user: User) -> None:
    """403 `demo_read_only` for a write the demo does not allow this user."""
    s = get_settings()
    if request.method in READ_METHODS or not (s.DEMO_PERSONA_READONLY or s.DEMO_READONLY) or is_admin(user):
        return
    path = request.url.path
    persona = user.is_demo and user.auth_provider == "demo"
    if s.DEMO_PERSONA_READONLY and persona and not path.startswith(PERSONA_WRITES_OK):
        raise AppError(403, "demo_read_only", f"{user.display_name}'s data is read-only in this demo. "
                       "Continue as a new user to try it with your own data.")
    own = ((request.method == "POST" and path.startswith(OWN_POSTS_OK))
           or (request.method == "PUT" and path == "/v1/profile"))
    if s.DEMO_READONLY and not own:
        raise AppError(403, "demo_read_only", "This part of the demo is read-only right now.")
