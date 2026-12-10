"""Shared fixtures. Every test runs with fake LLM + fake embeddings and its own clean database.

SQLite by default (a temp file). Set TEST_DATABASE_URL=postgresql+psycopg://.../calibrada_test to run
the same tests on PostgreSQL + pgvector (CI does this). The tests drop and recreate every table, so the
database name must end in "_test"; it is created on the server if missing. Never point this at the
app database: it would lose its data and its Alembic version.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="calibrada-tests-"))
os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}"),
    "JWT_SECRET": "test-secret-that-is-at-least-32-bytes-long",
    "DEMO_LOGIN": "true",
    "GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
    "LLM_PROVIDER": "fake", "LLM_MODEL": "", "JUDGE_PROVIDER": "", "JUDGE_MODEL": "",
    "EMBED_PROVIDER": "fake",
    "ACTIVE_SCORER": "auto", "ML_ARTIFACT_DIR": str(_TMP / "artifacts"),
    "LLM_CACHE_DIR": str(_TMP / "llm_cache"), "FILE_STORE_DIR": str(_TMP / "files"),
    "EVAL_HISTORY_PATH": str(_TMP / "runs.jsonl"), "SLACK_WEBHOOK_URL": "", "SCHEDULER_ENABLED": "false",
    "PROMPT_PINS": "", "ADMIN_EMAILS": "", "MLFLOW_DISABLE": "1", "MLFLOW_TRACKING_URI": "",
    "BACKGROUND_RANKING": "false",  # the tests that cover the background path switch it on
    "DEV_MODE": "false",  # what users get; tests that need the developer view use the dev_mode fixture
    "LOG_DIR": str(_TMP / "logs"), "LOG_FORMAT": "json", "LOG_LEVEL": "INFO",  # never the repo's var/logs
})

from sqlalchemy import create_engine, make_url, text  # noqa: E402

from backend.app.config import get_settings  # noqa: E402
from backend.app.db import Base, SessionLocal, get_engine, reset_engine  # noqa: E402


def _ensure_postgres_test_database(url: str) -> None:
    parsed = make_url(url)
    if not parsed.get_backend_name().startswith("postgresql"):
        return
    name = parsed.database or ""
    if not name.endswith("_test"):
        raise pytest.UsageError(
            f"TEST_DATABASE_URL points at database {name!r}; the tests wipe it, so its name must end in '_test'"
            " (e.g. .../calibrada_test)."
        )
    admin = create_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()


_ensure_postgres_test_database(os.environ["DATABASE_URL"])
get_settings.cache_clear()
reset_engine()


def recreate_schema() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def dev_mode(monkeypatch):
    """DEV_MODE=true for one test: Lab endpoints open, debug fields and raw posting text in responses."""
    monkeypatch.setenv("DEV_MODE", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.setenv("DEV_MODE", "false")
    get_settings.cache_clear()


@pytest.fixture
def clean_db():
    """Empty schema, nothing seeded."""
    recreate_schema()
    yield


@pytest.fixture
def session(clean_db):
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def seeded(session):
    """Ana + Ben + the 40 fixture postings ingested through the real pipeline, matches computed."""
    from backend.app.services.demo_data import seed

    seed(session)
    return session


@pytest.fixture
def client(seeded):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    with TestClient(app) as c:
        yield c


def login(client, who: str = "ana") -> dict:
    r = client.post("/v1/auth/demo", json={"user": who})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def ana(client):
    return login(client, "ana")


@pytest.fixture
def ben(client):
    return login(client, "ben")


def pid(session, source_id: str) -> int:
    """DB id of a fixture posting by its source_id (fx-005 ...)."""
    from sqlalchemy import select

    from backend.app.models import Posting

    return session.scalar(select(Posting.id).where(Posting.source_id == source_id))
