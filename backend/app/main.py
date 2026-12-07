"""FastAPI app: CORS, error handlers, router registration, scheduler start.

To add a router: create backend/app/routers/<name>.py with `router = APIRouter(...)` and add its
module name to ROUTERS below (one line, alphabetical, to keep merge conflicts small).
"""

import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app import errors
from backend.app.config import bind_host, check_secrets, get_settings

ROUTERS = ["admin", "agent", "analyze", "applications", "auth", "cv", "evals", "feedback", "health", "jobs",
           "preferences", "profile"]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from ingest.scheduler import start_scheduler

    app.state.scheduler = start_scheduler()
    yield
    if app.state.scheduler:
        app.state.scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    # A deployed server, or a dev server listening beyond localhost, with the placeholder JWT_SECRET stops here.
    check_secrets(get_settings(), bind_host())
    app = FastAPI(title="AutoCV Calibrada API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Trace-Id"])
    errors.install(app)
    for name in ROUTERS:
        app.include_router(importlib.import_module(f"backend.app.routers.{name}").router)
    return app


app = create_app()
