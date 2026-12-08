"""Grid search --db mode (evals/grid_search.py db_table): it reads public postings only, and it leaves the process's
database settings as it found them."""

import os

import pytest
from sqlalchemy import func, select

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.config import get_settings
from backend.app.models import Posting, User
from backend.app.services import jobs
from evals import grid_search as gs

PRIVATE_TEXT = ("Junior Glassblower - Ottawa, ON (Hybrid)\n\nRequirements:\n- Glassblowing\n- SQL\n\n"
                "Salary: $45,000 - $55,000 per year.")


def _sqlite_path() -> str:
    url = get_settings().resolved_database_url
    if not url.startswith("sqlite:///"):
        pytest.skip("db_table copies a SQLite file; this run uses another database")
    return url.removeprefix("sqlite:///")


def _only_ana(session) -> None:
    """db_table wants a run database with exactly one user, so take Ben out of this test database."""
    session.delete(session.scalar(select(User).where(User.email == "ben.demo@example.com")))
    session.commit()


def test_db_table_reads_public_postings_only(client, ana, seeded, monkeypatch):
    """Idea from Carlos's PR #124: a job pasted through the API (scope=private) never enters the dataset."""
    db_path = _sqlite_path()
    _only_ana(seeded)
    r = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT})
    assert r.status_code == 201, r.text
    private_id = r.json()["posting"]["id"]
    assert r.json()["posting"]["scope"] == "private"

    seen: list[int] = []
    real_view = jobs.posting_view
    monkeypatch.setattr(jobs, "posting_view", lambda p: seen.append(p.id) or real_view(p))
    table = gs.db_table(db_path)

    n_public = seeded.scalar(select(func.count()).select_from(Posting).where(Posting.scope == "public"))
    assert private_id not in seen
    assert len(seen) == n_public > 0
    assert len(table["set_id"]) == n_public


def test_db_table_leaves_database_url_and_settings_unchanged(seeded):
    db_path = _sqlite_path()
    _only_ana(seeded)
    env_before, url_before = os.environ.get("DATABASE_URL"), get_settings().resolved_database_url

    gs.db_table(db_path)

    assert os.environ.get("DATABASE_URL") == env_before
    assert get_settings().resolved_database_url == url_before
