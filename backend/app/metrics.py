"""In-process request and guardrail counters for the admin Monitoring page (GET /v1/admin/metrics).

No new dependency and no second instrumentation: `install()` adds an `observability` sink, so the numbers come from
the structured events the app already logs (`http.request`, `ratelimit.hit`, `embed.cache`). Everything here lives
in this process's memory and resets on restart; the database-backed numbers are in services/monitoring.py.
One process serves the API (infra/api-entrypoint.sh runs a single uvicorn worker), so one collector sees it all.
"""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from dataclasses import dataclass

from backend.app.observability import add_sink

# Requests kept for the latency and rate windows. At the demo's traffic this is hours; past it the oldest go first.
MAX_REQUESTS = 50_000
# The Monitoring page polls this route every ~10 s: counting it would make an idle server look busy.
SELF_ROUTES = {"/v1/admin/metrics"}
# Error codes that mean a guardrail refused the request (backend/app/guardrails.py, ratelimit.py, auth.py).
# "rate_limited" is not listed: those hits arrive as `ratelimit.hit` events, which also say which counter tripped.
GUARDRAIL_CODES = {"too_many_attempts", "demo_full", "demo_read_only", "request_too_large", "ai_paused"}
# Error codes of a refused upload (CV, job file, redact preview): services/documents.py, routers/cv.py, intake.
UPLOAD_REJECT_CODES = {"file_too_large", "too_many_pages", "page_too_large", "unsupported_type", "image_not_supported",
                       "unreadable_file", "empty_file", "no_text", "too_little_text", "cv_too_long",
                       "request_too_large"}


@dataclass(frozen=True)
class RequestSample:
    at: float  # time.time()
    group: str  # route group: "jobs", "profile", "health"... (route_group)
    status: int
    ms: float


_lock = threading.Lock()
_started = time.time()
_requests: deque[RequestSample] = deque(maxlen=MAX_REQUESTS)
_guardrails: Counter[str] = Counter()
_uploads: Counter[str] = Counter()
_embed: Counter[str] = Counter()
_remove_sink = None


def route_group(route: str) -> str:
    """'/v1/jobs/{posting_id}' -> 'jobs', '/health' -> 'health', '-' (no route matched) -> 'unmatched'."""
    parts = [p for p in route.split("/") if p]
    if not parts or route == "-":
        return "unmatched"
    return parts[1] if parts[0] == "v1" and len(parts) > 1 else parts[0]


def _on_event(record: dict) -> None:
    """The observability sink: count the events this module cares about. Never raises past _emit's guard."""
    event = record.get("event")
    if event == "http.request":
        route = str(record.get("route") or "-")
        if route in SELF_ROUTES:
            return
        code = record.get("error_code")
        with _lock:
            _requests.append(RequestSample(time.time(), route_group(route), int(record.get("status") or 0),
                                           float(record.get("duration_ms") or 0.0)))
            if code in GUARDRAIL_CODES:
                _guardrails[str(code)] += 1
            if code in UPLOAD_REJECT_CODES:
                _uploads[str(code)] += 1
    elif event == "ratelimit.hit":
        scope = str(record.get("scope") or "other")
        name = f"quota_{record.get('kind')}" if scope == "quota" else scope
        with _lock:
            _guardrails[name] += 1
    elif event == "embed.cache":
        with _lock:
            _embed["batches"] += 1
            for field in ("requested", "memo_hits", "db_hits", "misses"):
                _embed[field] += int(record.get(field) or 0)


def install() -> None:
    """Start counting (main.create_app). Idempotent: a second call does not double-count."""
    global _remove_sink
    if _remove_sink is None:
        _remove_sink = add_sink(_on_event)


def reset() -> None:
    """Forget every sample and counter and restart the uptime clock (tests)."""
    global _started
    with _lock:
        _requests.clear()
        _guardrails.clear()
        _uploads.clear()
        _embed.clear()
        _started = time.time()


def started_at() -> float:
    return _started


def requests_since(since: float) -> list[RequestSample]:
    """Copies of the samples newer than `since` (time.time()), oldest first."""
    with _lock:
        return [r for r in _requests if r.at >= since]


def guardrail_hits() -> dict[str, int]:
    with _lock:
        return dict(_guardrails)


def upload_rejections() -> dict[str, int]:
    with _lock:
        return dict(_uploads)


def embedding_counts() -> dict[str, int]:
    with _lock:
        return dict(_embed)
