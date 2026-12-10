"""Uniform errors: every failure is {code, message, trace_id}; validation errors stay 422.

The request middleware also writes the one log line per request (backend/app/observability.py): method, route
template, status, time, trace id, user id and, on a failure, the error code. The trace id is the one users see
("trace <id>") and the one in the X-Trace-Id header, so it finds the request in the logs.
"""

import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.observability import log_context, log_event, log_exception, new_trace_id

QUIET_PATHS = {"/health"}  # polled by containers and uptime checks: logged at debug level


class AppError(Exception):
    """Raise from services/routers: AppError(404, "not_found", "Job not found")."""

    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "-")


def _body(request: Request, code: str, message: str, **extra) -> dict:
    return {"code": code, "message": message, "trace_id": trace_id(request), **extra}


def _note_error(request: Request, code: str, message: str | None = None) -> None:
    """Remember the error code (and our own message) for the request's log line."""
    request.state.error_code = code
    request.state.error_message = message


def _route(request: Request) -> str:
    """The route template (/v1/jobs/{posting_id}), never the filled-in path; '-' when no route matched."""
    route = request.scope.get("route")
    return getattr(route, "path", None) or "-"


def _internal_error(request: Request) -> JSONResponse:
    return JSONResponse(_body(request, "internal_error", "Something went wrong. Quote the trace id."),
                        status_code=500)


def install(app: FastAPI) -> None:
    """Register the trace/log middleware and every exception handler on `app`."""
    @app.middleware("http")
    async def trace_and_log(request: Request, call_next):
        with log_context(trace_id=new_trace_id()) as ctx:
            request.state.trace_id = ctx["trace_id"]
            start = time.perf_counter()
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - logged with its stack; the user gets the trace id
                log_exception("http.unhandled_error", exc, method=request.method, route=_route(request))
                _note_error(request, "internal_error")
                response = _internal_error(request)
            response.headers["X-Trace-Id"] = ctx["trace_id"]
            status = response.status_code
            level = "error" if status >= 500 else "warning" if status >= 400 else "info"
            if request.url.path in QUIET_PATHS and status < 400:
                level = "debug"
            log_event("http.request", level=level, duration_ms=(time.perf_counter() - start) * 1000,
                      method=request.method, route=_route(request), status=status,
                      error_code=getattr(request.state, "error_code", None),
                      error_message=getattr(request.state, "error_message", None))
            return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        _note_error(request, exc.code, exc.message)  # our own fixed sentences: no user content
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return JSONResponse(_body(request, exc.code, exc.message), status_code=exc.status, headers=headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error")
        _note_error(request, code)
        return JSONResponse(_body(request, code, str(exc.detail)), status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        # Field paths and error types only: the rejected input can be anything the user typed.
        _note_error(request, "validation_error",
                    "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['type']}" for e in exc.errors()[:5]))
        return JSONResponse(_body(request, "validation_error", "Some fields are invalid.", details=details),
                            status_code=422)

    @app.exception_handler(OverflowError)
    @app.exception_handler(DataError)
    async def invalid_value(request: Request, exc: Exception):
        """A value the database can't store: a number past its integer columns (SQLite raises OverflowError,
        Postgres DataError) or a NUL character in text (Postgres). The client's input, so a 422, not a 500."""
        log_event("http.invalid_value", error_type=type(exc).__name__)  # the type only: the value may be CV text
        return JSONResponse(_body(request, "invalid_value", "A number is out of range or the text has a character "
                                  "we can't store."), status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        # Normally the middleware above catches it first; this is the fallback for errors outside it.
        log_exception("http.unhandled_error", exc, method=request.method, route=_route(request))
        return _internal_error(request)
