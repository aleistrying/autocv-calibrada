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
from collections import defaultdict, deque

from fastapi import Depends

from backend.app.auth import current_user
from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.observability import log_event

HOUR = 3600
DAY = 24 * HOUR

_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


def _allow(key: str, limit: int, window_s: int, now: float) -> bool:
    """Sliding window: drop timestamps older than the window, then compare the count with the limit."""
    q = _hits[key]
    while q and q[0] <= now - window_s:
        q.popleft()
    return len(q) < limit


def check_llm_quota(user: User, now: float | None = None) -> None:
    """Raise 429 when the user's hourly or the global daily limit is used up; otherwise count this call."""
    s = get_settings()
    now = time.time() if now is None else now
    checks = []
    if s.LLM_RATE_LIMIT_PER_HOUR > 0:
        checks.append((f"user:{user.id}", s.LLM_RATE_LIMIT_PER_HOUR, HOUR,
                       f"You reached {s.LLM_RATE_LIMIT_PER_HOUR} AI requests this hour. Try again later."))
    if s.LLM_RATE_LIMIT_GLOBAL_PER_DAY > 0:
        checks.append(("global", s.LLM_RATE_LIMIT_GLOBAL_PER_DAY, DAY,
                       "AutoCV reached today's AI budget for the test. Try again tomorrow."))
    with _lock:
        for key, limit, window, message in checks:
            if not _allow(key, limit, window, now):
                log_event("ratelimit.hit", level="warning", scope="global" if key == "global" else "user",
                          limit=limit, window_s=window)
                raise AppError(429, "rate_limited", message)
        for key, _, _, _ in checks:
            _hits[key].append(now)


def llm_quota(user: User = Depends(current_user)) -> User:
    """Route dependency: use instead of current_user on routes that call the LLM."""
    check_llm_quota(user)
    return user


def reset() -> None:
    """Forget every counter (tests)."""
    with _lock:
        _hits.clear()


# ---------------------------------------------------------------------------------------- password sign-in
# Failed password attempts per email in a rolling 15 minutes. Always on (PASSWORD_LOGIN has no key to burn, but
# a guessable password does). Same in-memory caveat as above.
LOGIN_FAILURES_LIMIT = 10
LOGIN_WINDOW_S = 15 * 60


def check_login_attempts(email: str, now: float | None = None) -> None:
    """Raise 429 once an email has LOGIN_FAILURES_LIMIT failures in the window, even for the right password."""
    now = time.time() if now is None else now
    with _lock:
        if not _allow(f"login:{email.strip().lower()}", LOGIN_FAILURES_LIMIT, LOGIN_WINDOW_S, now):
            raise AppError(429, "too_many_attempts", "Too many sign-in attempts. Wait 15 minutes, then try again.")


def record_login_failure(email: str, now: float | None = None) -> None:
    with _lock:
        _hits[f"login:{email.strip().lower()}"].append(time.time() if now is None else now)
