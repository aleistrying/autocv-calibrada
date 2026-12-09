"""Central logging: every backend event goes through `log_event`, so it is easy to find what went wrong and when.

One line per event, JSON Lines in a rotating file (`LOG_DIR/app.jsonl`) and JSON or text on stdout
(`LOG_FORMAT`). Every line gets the time, the level, the request's `trace_id` (the id users see in an error
as "trace <id>") and the signed-in `user_id` (never the email). Plain `logging.getLogger(...)` calls in the
code base go to the same handlers and get the same fields.

Privacy (AGENTS.md rule 4): `safe_fields` runs on every event. It masks keys that can hold CV text, prompts,
model output, contact details or credentials, scrubs emails, phone numbers and tokens out of every string, and
truncates long strings. Log counts, ids, names of fields and types of errors; never values a person wrote.

Extension points, all in this file: `add_sink` (another destination, e.g. an OpenTelemetry exporter),
`SENSITIVE_WORDS` / `SAFE_SUFFIXES` (the redaction rules), `_emit` (sampling would go here).
Standard library only (plus settings), so `ai`, `ingest` and the services can all import it.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import re
import sys
import time
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from datetime import UTC, datetime
from typing import Any

EVENT_LOGGER = "calibrada.events"
LOG_FILE = "app.jsonl"
MAX_FILE_BYTES = 5 * 1024 * 1024
BACKUP_FILES = 5
MAX_STRING = 200  # characters kept of any string value
MAX_ITEMS = 20  # items kept of any list
MAX_DEPTH = 3  # nested dicts deeper than this are dropped
REDACTED = "[redacted]"

# ------------------------------------------------------------------------------------------- redaction rules
# A key is split on "_" (and lower-cased); if any part is one of these words its value is masked...
SENSITIVE_WORDS = {
    "text", "cv", "resume", "prompt", "content", "contents", "body", "raw", "reply", "output", "answer", "question",
    "quote", "evidence", "value", "values", "summary", "description", "notes", "args", "fact", "facts", "skill",
    "skills",
    "password", "passwd", "pwd", "token", "authorization", "auth", "secret", "apikey", "key", "cookie", "credentials",
    "webhook", "email", "phone", "address",
}
# ...unless its last part says the value is metadata about the content, not the content itself.
SAFE_SUFFIXES = {
    "count", "counts", "chars", "len", "length", "bytes", "tokens", "ms", "s", "pages", "lines", "items",
    "id", "ids", "version", "type", "types", "kind", "kinds", "status", "code", "name", "names", "fields", "hash",
    "enabled",
}
# Whole keys that always hold a person's name or a file name that may contain it.
SENSITIVE_KEYS = {"name", "display_name", "full_name", "first_name", "last_name", "username", "user_name",
                  "filename", "file_name", "email", "phone"}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w.])(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?![\w])"
                    r"|(?<![\w.])\+\d{10,15}(?!\w)")
_JWT = re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}")
_BEARER = re.compile(r"(?i)\b(bearer|token|api[_-]?key|password|secret)(\s*[=:]\s*|\s+)[^\s,;'\"]+")
_SECRET = re.compile(r"\b(?:sk|pk|rk|xox[abp]|ghp|gho|hf)[-_][A-Za-z0-9_-]{12,}")
_PYDANTIC_INPUT = re.compile(r"input_value=.*?(?=, input_type=|\]$|$)", re.S)


def scrub_text(value: str, limit: int = MAX_STRING) -> str:
    """Remove emails, phone numbers, JWTs, bearer tokens and API keys from a string, then truncate it."""
    out = _PYDANTIC_INPUT.sub("input_value=[redacted]", value)
    out = _JWT.sub("[token]", out)
    out = _SECRET.sub("[secret]", out)
    out = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", out)
    out = _EMAIL.sub("[email]", out)
    out = _PHONE.sub("[phone]", out)
    if len(out) > limit:
        out = out[:limit] + f"...(+{len(out) - limit} chars)"
    return out


def is_sensitive_key(key: str) -> bool:
    """True when a field with this name could hold content or credentials (see the rules above)."""
    k = key.lower().replace("-", "_")
    if k in SENSITIVE_KEYS:
        return True
    parts = [p for p in k.split("_") if p]
    if not parts or parts[-1] in SAFE_SUFFIXES:
        return False
    return any(p in SENSITIVE_WORDS for p in parts)


def _safe_value(key: str, value: Any, depth: int) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        if depth >= MAX_DEPTH:
            return f"[{len(value)} keys]"
        if key.lower().endswith("counts"):  # e.g. redaction_counts={"email": 1}: keep the labels, numbers only
            return {scrub_text(str(k), 40): v for k, v in value.items() if isinstance(v, (int, float))}
        return safe_fields(value, depth + 1)
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        out = [_safe_value(key, v, depth + 1) for v in items[:MAX_ITEMS]]
        return out + [f"...(+{len(items) - MAX_ITEMS} items)"] if len(items) > MAX_ITEMS else out
    if isinstance(value, datetime):
        return value.isoformat()
    return scrub_text(str(value))


def safe_fields(fields: dict[str, Any], depth: int = 0) -> dict[str, Any]:
    """The fields that may be logged: sensitive keys masked, strings scrubbed and truncated, nesting capped."""
    out: dict[str, Any] = {}
    for key, value in fields.items():
        key = str(key)
        out[key] = REDACTED if is_sensitive_key(key) and value is not None else _safe_value(key, value, depth)
    return out


# Exception types whose message we write ourselves or that describe the network, not the data. Any other
# exception's message may quote what it was processing (a SQL error lists the row's values, a ValueError can
# quote CV or posting text), so only its type and stack are logged.
SAFE_MESSAGE_TYPES = {"AppError", "LLMError", "TimeoutError", "ConnectionError", "ConnectionRefusedError",
                      "FileNotFoundError", "PermissionError", "TimeoutExpired"}
SAFE_MESSAGE_MODULES = ("httpx", "httpcore", "ssl", "socket")


def safe_error(exc: BaseException) -> str | None:
    """One scrubbed line about an exception, or None when its message could hold user content.

    Validation errors give field paths and error types only. A database error gives the driver's first line
    ("database is locked", "duplicate key value violates unique constraint ..."), never the SQL parameters."""
    errors = getattr(exc, "errors", None)
    if callable(errors) and type(exc).__name__ in ("ValidationError", "RequestValidationError"):
        try:
            parts = [f"{'.'.join(str(x) for x in e.get('loc', ())) or 'root'}: {e.get('type', '?')}"
                     for e in errors()[:5]]
            return scrub_text("; ".join(parts))
        except Exception:  # noqa: BLE001
            return None
    orig = getattr(exc, "orig", None)  # sqlalchemy DBAPIError: the driver's own error
    if orig is not None and type(exc).__module__.startswith("sqlalchemy"):
        first = str(orig).splitlines()[0] if str(orig) else ""
        return scrub_text(first)
    name, module = type(exc).__name__, type(exc).__module__ or ""
    if name in SAFE_MESSAGE_TYPES or module.startswith(SAFE_MESSAGE_MODULES):
        return scrub_text(str(exc).splitlines()[0]) if str(exc) else None
    return None


def root_cause(exc: BaseException) -> BaseException:
    """Follow `raise ... from ...` links to the original exception."""
    while exc.__cause__ is not None:
        exc = exc.__cause__
    return exc


# ----------------------------------------------------------------------------------------- request context
# One mutable dict per request or job. It is the SAME dict in every thread and task started from that request
# (a context copy shares the dict), so `bind(user_id=...)` inside a sync dependency is seen by the middleware.
_context: ContextVar[dict | None] = ContextVar("calibrada_log_context", default=None)


def new_trace_id() -> str:
    """12 hex characters, the id shown to users as "trace <id>"."""
    return uuid.uuid4().hex[:12]


@contextmanager
def log_context(trace_id: str | None = None, **fields: Any) -> Iterator[dict]:
    """Start a request or a background job: every event inside carries its trace id (and `fields`)."""
    ctx = {"trace_id": trace_id or new_trace_id(), **fields}
    token = _context.set(ctx)
    try:
        yield ctx
    finally:
        _context.reset(token)


def bind(**fields: Any) -> None:
    """Add fields (e.g. user_id) to the current request's context; a no-op outside one."""
    ctx = _context.get()
    if ctx is not None:
        ctx.update(fields)


def current_trace_id() -> str | None:
    """The trace id of the request or job being handled, or None outside one."""
    ctx = _context.get()
    return ctx.get("trace_id") if ctx else None


def in_context(fn: Callable) -> Callable:
    """Wrap `fn` so a worker thread (ThreadPoolExecutor) runs it with this request's trace id."""
    ctx = copy_context()

    def run(*args, **kwargs):
        return ctx.copy().run(fn, *args, **kwargs)

    return run


# ------------------------------------------------------------------------------------------- the one function
Sink = Callable[[dict], None]
_sinks: list[Sink] = []


def add_sink(sink: Sink) -> Callable[[], None]:
    """Send every (already redacted) event record to `sink` too. Returns a function that removes it."""
    _sinks.append(sink)
    return lambda: _sinks.remove(sink) if sink in _sinks else None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _context_fields() -> dict:
    ctx = _context.get() or {}
    return {k: v for k, v in ctx.items() if v is not None}


def log_event(event: str, level: str = "info", duration_ms: float | None = None, **fields: Any) -> dict:
    """Log one structured event, e.g. `log_event("cv.upload", size_bytes=1234, pages=2)`.

    `event` is a dotted name (area.action). Adds ts, level, trace_id and user_id from the context, and
    duration_ms when given. Every field goes through `safe_fields` first. Never raises. Returns the record."""
    try:
        record = {"ts": _now(), "level": level.lower(), "event": event, **_context_fields()}
        if duration_ms is not None:
            record["duration_ms"] = round(float(duration_ms), 1)
        record.update({k: v for k, v in safe_fields(fields).items() if v is not None})  # no empty fields
        _emit(record)
        return record
    except Exception:  # noqa: BLE001 - logging must never break the feature
        return {}


def _emit(record: dict) -> None:
    """Every event passes here: the place for sampling or another destination."""
    level = logging.getLevelName(record["level"].upper())
    logging.getLogger(EVENT_LOGGER).log(level if isinstance(level, int) else logging.INFO, record["event"],
                                        extra={"event_record": record})
    for sink in list(_sinks):
        try:
            sink(record)
        except Exception:  # noqa: BLE001 - a broken sink must not break logging
            pass


def _stack(exc: BaseException) -> list[str]:
    """The last 12 frames as "app/services/jobs.py:153 in get_feed": where, never the variables' values."""
    return [f"{'/'.join((f.filename or '?').replace(chr(92), '/').split('/')[-3:])}:{f.lineno} in {f.name}"
            for f in traceback.extract_tb(exc.__traceback__)[-12:]]


def log_exception(event: str, exc: BaseException, level: str = "error", **fields: Any) -> dict:
    """Log an exception: its type, the stack (file:line in function, no values) and, only for the types in
    SAFE_MESSAGE_TYPES / SAFE_MESSAGE_MODULES and database errors, a scrubbed one-line message."""
    stack = _stack(exc)
    cause = root_cause(exc)
    extra = {"cause_type": type(cause).__name__} if cause is not exc else {}
    return log_event(event, level=level, error_type=type(exc).__name__, error=safe_error(exc), stack=stack,
                     **extra, **fields)


@contextmanager
def timed(event: str, level: str = "info", **fields: Any) -> Iterator[dict]:
    """Time a block and log it once: `with timed("feed.load", user_id=1) as f: ...; f["shown"] = 10`.

    Fields added to the yielded dict are logged too. If the block raises, the event is logged with ok=false
    and the error type (level error, or warning for an expected AppError below 500), then re-raised."""
    extra: dict[str, Any] = {}
    start = time.perf_counter()
    try:
        yield extra
    except BaseException as exc:
        ms = (time.perf_counter() - start) * 1000
        status = getattr(exc, "status", 500)
        lvl = "warning" if isinstance(status, int) and status < 500 else "error"
        code = getattr(exc, "code", None)
        log_event(event, level=lvl, duration_ms=ms, ok=False, error_type=type(exc).__name__,
                  error_code=code if isinstance(code, str) else None, **fields, **extra)
        raise
    log_event(event, level=level, duration_ms=(time.perf_counter() - start) * 1000, ok=True, **fields, **extra)


def log_http(service: str, host: str, status: int | None, duration_ms: float, error: BaseException | None = None,
             **fields: Any) -> None:
    """An outbound HTTP call: which service, which host, status and time. Never the URL path, query or body."""
    ok = error is None and status is not None and status < 400
    log_event("http.outbound", level="info" if ok else "warning", duration_ms=duration_ms, service=service,
              host=host, status=status, ok=ok, error_type=type(error).__name__ if error else None, **fields)


# ------------------------------------------------------------------------------------------------ handlers
class _Formatter(logging.Formatter):
    """Renders event records and plain `logging` records the same way, as JSON or as one readable line."""

    def __init__(self, fmt: str = "json"):
        super().__init__()
        self.fmt = fmt

    def record_dict(self, record: logging.LogRecord) -> dict:
        event = getattr(record, "event_record", None)
        if event is not None:
            return event
        out = {"ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
               .replace("+00:00", "Z"), "level": record.levelname.lower(), "event": "log", "logger": record.name,
               **_context_fields(), "msg": scrub_text(record.getMessage(), 500)}
        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            out["error_type"] = type(exc).__name__
            out["stack"] = _stack(exc)
        return out

    def format(self, record: logging.LogRecord) -> str:
        data = self.record_dict(record)
        if self.fmt == "json":
            return json.dumps(data, default=str, ensure_ascii=False)
        head = f"{data['ts']} {data['level'].upper():7} {data['event']}"
        rest = " ".join(f"{k}={json.dumps(v, default=str, ensure_ascii=False) if not isinstance(v, str) else v}"
                        for k, v in data.items() if k not in ("ts", "level", "event"))
        return f"{head} {rest}".rstrip()


class _StdoutHandler(logging.StreamHandler):
    """Writes to whatever sys.stdout is at the time (pytest and uvicorn --reload swap it)."""

    @property
    def stream(self):  # type: ignore[override]
        return sys.stdout

    @stream.setter
    def stream(self, _value) -> None:
        pass


_configured: dict[str, Any] = {}


def is_configured() -> bool:
    """True once `configure()` has run in this process."""
    return bool(_configured)


def configure(level: str | None = None, fmt: str | None = None, log_dir: str | None = None,
              force: bool = False) -> None:
    """Install the stdout and file handlers on the root logger, once per process (settings: LOG_LEVEL,
    LOG_FORMAT, LOG_DIR; empty LOG_DIR = no file). Called by the app factory and the CLIs."""
    from backend.app.config import get_settings

    if _configured and not force:
        return
    s = get_settings()
    level = (level or s.LOG_LEVEL or "INFO").upper()
    fmt = (fmt or s.LOG_FORMAT or "text").lower()
    log_dir = s.LOG_DIR if log_dir is None else log_dir
    root = logging.getLogger()
    for h in [h for h in root.handlers if getattr(h, "_calibrada", False)]:
        root.removeHandler(h)
        h.close()
    console = _StdoutHandler()
    console.setFormatter(_Formatter("json" if fmt == "json" else "text"))
    handlers: list[logging.Handler] = [console]
    path = None
    if log_dir:
        path = s.path(log_dir) / LOG_FILE
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            file = logging.handlers.RotatingFileHandler(path, maxBytes=MAX_FILE_BYTES, backupCount=BACKUP_FILES,
                                                        encoding="utf-8")
            file.setFormatter(_Formatter("json"))  # the file is always JSON Lines: grep- and jq-friendly
            handlers.append(file)
        except OSError:
            path = None
    for h in handlers:
        h._calibrada = True  # type: ignore[attr-defined]
        root.addHandler(h)
    root.setLevel(level)
    logging.getLogger(EVENT_LOGGER).disabled = False
    for noisy in ("httpx", "httpcore"):  # one line per request each; http.outbound already covers ours
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured.update(level=level, fmt=fmt, file=str(path) if path else None)


def log_file() -> str | None:
    """Where the JSON Lines file is (None when LOG_DIR is empty or configure() has not run)."""
    return _configured.get("file")
