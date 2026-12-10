"""FastAPI app: logging, CORS, error handlers, router registration, scheduler start.

To add a router: create backend/app/routers/<name>.py with `router = APIRouter(...)` and add its
module name to ROUTERS below (one line, alphabetical, to keep merge conflicts small).
"""

import importlib
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app import errors, guardrails, metrics, observability
from backend.app.config import bind_host, check_secrets, get_settings

ROUTERS = ["account", "admin", "agent", "analyze", "applications", "auth", "cv", "evals", "feedback", "health",
           "jobs", "preferences", "profile"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    from ingest.scheduler import start_scheduler

    app.state.scheduler = start_scheduler()
    import threading

    from ai.redact import warm_second_pass

    def warm() -> None:  # the local Ollama may still be starting: retry ~5 min
        import time

        for _ in range(30):
            cfg = get_settings()  # only the local model is warmed: a Bedrock warm-up would be a paid call
            if cfg.REDACT_SECOND_PASS.strip().lower() != "llm" or cfg.REDACT_LLM_PROVIDER.strip().lower() != "ollama":
                return
            if warm_second_pass():
                return
            time.sleep(10)

    threading.Thread(target=warm, daemon=True, name="redact-warmup").start()  # sends no CV text
    observability.log_event("app.start", scheduler=bool(app.state.scheduler), **_startup_fields())
    yield
    if app.state.scheduler:
        app.state.scheduler.shutdown(wait=False)
    observability.log_event("app.stop")


def _startup_fields() -> dict:
    """What this instance runs with, so a log shows which provider/model answered. No secrets, no URLs."""
    s = get_settings()
    return {"app_env": s.APP_ENV, "llm_provider": s.LLM_PROVIDER, "llm_model": s.LLM_MODEL or "-",
            "embed_provider": s.EMBED_PROVIDER, "db_kind": "postgresql" if s.is_postgres else "sqlite",
            "dev_mode": s.DEV_MODE, "demo_login": s.DEMO_LOGIN, "password_login_enabled": s.PASSWORD_LOGIN,
            "rerank_enabled": s.LLM_RERANK_ENABLED, "log_file": observability.log_file()}


def create_app() -> FastAPI:
    observability.configure()  # LOG_LEVEL, LOG_FORMAT, LOG_DIR; every log line carries the request's trace id
    metrics.install()  # in-process counters for /v1/admin/metrics, fed by the events above
    # A deployed server, or a dev server listening beyond localhost, with the placeholder JWT_SECRET stops here.
    check_secrets(get_settings(), bind_host())
    app = FastAPI(title="AutoCV Calibrada API", version="0.1.0", lifespan=lifespan,
                  dependencies=[Depends(guardrails.ip_guard)])  # per-address rate and body size, every route
    errors.install(app)  # before CORS, so CORS wraps it and a 500 built there still reaches the browser
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Trace-Id"])
    for name in ROUTERS:
        app.include_router(importlib.import_module(f"backend.app.routers.{name}").router)
    return app


app = create_app()
