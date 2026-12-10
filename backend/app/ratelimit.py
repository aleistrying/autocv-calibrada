"""Usage limits for the routes that call the LLM (a public test must not burn the key's budget).

Two counters, both off when 0 (the default, so local runs and tests are unchanged):
- LLM_RATE_LIMIT_PER_HOUR: requests per signed-in user in any rolling hour;
- LLM_RATE_LIMIT_GLOBAL_PER_DAY: requests from everyone together in any rolling 24 hours.

The counters live in this process's memory: enough for the one-container deployments we run (EC2 demo,
free host). A restart resets them. Phase 3 (several containers) moves them to Redis or the database.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque

from fastapi import Depends, Request

from backend.app.auth import current_user
from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.observability import log_event

HOUR = 3600
DAY = 24 * HOUR

_lock = threading.Lock()
# key -> timestamps, least recently used first. Bounded: a sign-in attempt for every made-up email adds a key, so
# past MAX_TRACKED_KEYS the keys with nothing left in the longest window go first, then the least recently used.
_hits: OrderedDict[str, deque[float]] = OrderedDict()
MAX_TRACKED_KEYS = 10_000


def _allow(key: str, limit: int, window_s: int, now: float) -> bool:
    """Sliding window: drop timestamps older than the window, then compare the count with the limit.

    Reading never adds a key, so checking an unknown email costs no memory."""
    q = _hits.get(key)
    if q is None:
        return limit > 0
    while q and q[0] <= now - window_s:
        q.popleft()
    return len(q) < limit


def _record(key: str, now: float) -> None:
    """Count one hit for `key` (caller holds _lock) and keep the table under MAX_TRACKED_KEYS."""
    q = _hits.get(key)
    if q is None:
        q = _hits[key] = deque()
    _hits.move_to_end(key)
    q.append(now)
    if len(_hits) > MAX_TRACKED_KEYS:
        for stale in [k for k, v in _hits.items() if not v or v[-1] <= now - DAY]:
            del _hits[stale]
        while len(_hits) > MAX_TRACKED_KEYS:
            _hits.popitem(last=False)


def _retry_after(key: str, window_s: int, now: float) -> int:
    """Seconds until the oldest hit of `key` leaves the window (at least 1)."""
    q = _hits.get(key)
    return max(1, int(q[0] + window_s - now) + 1) if q else 1


def _wait_text(seconds: int) -> str:
    return f"{seconds} s" if seconds < 90 else f"{(seconds + 59) // 60} min"


def check_llm_quota(user: User, now: float | None = None, kind: str = "other", ip: str = "") -> None:
    """Raise when an AI call is not allowed; otherwise count it.

    503 `ai_paused` while LLM_KILL_SWITCH is on. 429 `rate_limited` when the user's hourly limit, this client
    address's hourly limit, the global daily limit or the user's quota for this `kind` of call
    (analyze | agent | upload) is used up. Nothing is counted unless every check passes."""
    s = get_settings()
    now = time.time() if now is None else now
    if kind == "preview" and s.REDACT_SECOND_PASS.strip().lower() != "llm":
        return  # the CV privacy preview is a model call only when the second redaction pass is the LLM
    if s.LLM_KILL_SWITCH:
        raise AppError(503, "ai_paused", "The AI features are paused for now. Everything else still works.")
    quotas = {"analyze": s.USER_QUOTA_ANALYZE, "agent": s.USER_QUOTA_AGENT, "upload": s.USER_QUOTA_UPLOAD}
    checks = []
    if s.LLM_RATE_LIMIT_PER_HOUR > 0:
        checks.append((f"user:{user.id}", s.LLM_RATE_LIMIT_PER_HOUR, HOUR,
                       f"You reached {s.LLM_RATE_LIMIT_PER_HOUR} AI requests this hour. Try again later."))
    if s.LLM_RATE_LIMIT_IP_PER_HOUR > 0 and ip:
        checks.append((f"llm-ip:{ip}", s.LLM_RATE_LIMIT_IP_PER_HOUR, HOUR,
                       "This network reached its AI request limit for the hour. Try again later."))
    if quotas.get(kind, 0) > 0:
        checks.append((f"quota:{kind}:{user.id}", quotas[kind], DAY,
                       f"You used all {quotas[kind]} {kind} requests this demo allows each user."))
    if s.LLM_RATE_LIMIT_GLOBAL_PER_DAY > 0:
        checks.append(("global", s.LLM_RATE_LIMIT_GLOBAL_PER_DAY, DAY,
                       "AutoCV reached today's AI budget for the test. Try again tomorrow."))
    with _lock:
        for key, limit, window, message in checks:
            if not _allow(key, limit, window, now):
                log_event("ratelimit.hit", level="warning", scope="global" if key == "global" else key.split(":")[0],
                          kind=kind, limit=limit, window_s=window)
                raise AppError(429, "rate_limited", message, retry_after=_retry_after(key, window, now))
        for key, _, _, _ in checks:
            _record(key, now)


def llm_quota_for(kind: str):
    """Route dependency factory: use instead of current_user on routes that call the LLM, naming the kind of call
    so USER_QUOTA_<KIND> applies (analyze | agent | upload)."""
    def dependency(request: Request, user: User = Depends(current_user)) -> User:
        check_llm_quota(user, kind=kind, ip=client_ip(request))
        return user
    return dependency


def llm_quota(request: Request, user: User = Depends(current_user)) -> User:
    """Route dependency for AI routes with no quota of their own (suggested roles)."""
    check_llm_quota(user, ip=client_ip(request))
    return user


def client_ip(request: Request) -> str:
    """The TCP peer, or X-Forwarded-For behind the proxy (uvicorn --proxy-headers in infra/api-entrypoint.sh,
    where Caddy overwrites the header with the real address). "" when unknown."""
    return request.client.host if request.client else ""


def check_window(key: str, limit: int, window_s: int, message: str, now: float | None = None) -> None:
    """Count one hit of `key` or raise 429 `rate_limited` when `limit` hits are already in the window."""
    now = time.time() if now is None else now
    with _lock:
        if not _allow(key, limit, window_s, now):
            # The key's prefix only ("req-ip", "signup-ip"...): the rest is an address or a user id.
            log_event("ratelimit.hit", level="warning", scope=key.split(":")[0], limit=limit, window_s=window_s)
            raise AppError(429, "rate_limited", message, retry_after=_retry_after(key, window_s, now))

        _record(key, now)


def reset() -> None:
    """Forget every counter (tests)."""
    with _lock:
        _hits.clear()


# ---------------------------------------------------------------------------------------- password sign-in
# Failed password attempts in a rolling 15 minutes, always on (PASSWORD_LOGIN has no key to burn, but a guessable
# password does). Two counters, so a stranger can't lock someone else out (QA review 2026-12-07: the old counter
# was per email only, so 10 wrong passwords from anywhere locked the owner out for 15 minutes):
# - per email AND client address: 10 failures stop guessing one account from one address;
# - per client address: 50 failures stop one address trying many accounts (password spraying).
# The client address is the TCP peer, or X-Forwarded-For behind the proxy (uvicorn --proxy-headers in
# infra/api-entrypoint.sh). Same in-memory caveat as above.
LOGIN_FAILURES_LIMIT = 10
LOGIN_IP_FAILURES_LIMIT = 50
LOGIN_WINDOW_S = 15 * 60
TOO_MANY = "Too many sign-in attempts. Wait 15 minutes, then try again."


def _login_keys(email: str, ip: str) -> tuple[str, str]:
    address = ip.strip() or "unknown"
    return f"login:{email.strip().lower()}|{address}", f"login-ip:{address}"


def check_login_attempts(email: str, ip: str = "", now: float | None = None) -> None:
    """Raise 429 once this email from this address, or this address for any email, used up its failures.

    Checked before the password, so the right password is refused too while the window is full."""
    now = time.time() if now is None else now
    per_account, per_address = _login_keys(email, ip)
    with _lock:
        if not (_allow(per_account, LOGIN_FAILURES_LIMIT, LOGIN_WINDOW_S, now)
                and _allow(per_address, LOGIN_IP_FAILURES_LIMIT, LOGIN_WINDOW_S, now)):
            raise AppError(429, "too_many_attempts", TOO_MANY)


def record_login_failure(email: str, ip: str = "", now: float | None = None) -> None:
    """Count one failed password attempt against both the email + address key and the address key."""
    now = time.time() if now is None else now
    with _lock:
        for key in _login_keys(email, ip):
            _record(key, now)
