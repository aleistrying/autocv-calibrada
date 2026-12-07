"""Uniform errors: every failure is {code, message, trace_id}; validation errors stay 422."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("calibrada.errors")


class AppError(Exception):
    """Raise from services/routers: AppError(404, "not_found", "Job not found")."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "-")


def _body(request: Request, code: str, message: str, **extra) -> dict:
    return {"code": code, "message": message, "trace_id": trace_id(request), **extra}


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def add_trace_id(request: Request, call_next):
        request.state.trace_id = uuid.uuid4().hex[:12]
        response = await call_next(request)
        response.headers["X-Trace-Id"] = request.state.trace_id
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse(_body(request, exc.code, exc.message), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error")
        return JSONResponse(_body(request, code, str(exc.detail)), status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(_body(request, "validation_error", "Some fields are invalid.", details=details),
                            status_code=422)

    @app.exception_handler(OverflowError)
    @app.exception_handler(DataError)
    async def invalid_value(request: Request, exc: Exception):
        """A value the database can't store: a number past its integer columns (SQLite raises OverflowError,
        Postgres DataError) or a NUL character in text (Postgres). The client's input, so a 422, not a 500."""
        log.info("invalid value trace_id=%s: %s", trace_id(request), type(exc).__name__)  # no values: may be CV text
        return JSONResponse(_body(request, "invalid_value", "A number is out of range or the text has a character "
                                  "we can't store."), status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error trace_id=%s", trace_id(request))
        return JSONResponse(_body(request, "internal_error", "Something went wrong. Quote the trace id."),
                            status_code=500)
