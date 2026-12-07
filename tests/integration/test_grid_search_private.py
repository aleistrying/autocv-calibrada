"""The grid-search dataset is training data: a private analysis must never enter it (brief, PR 5)."""

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.config import get_settings
from backend.app.models import User
from backend.app.services.jobs import analyze_private
from evals import grid_search as gs

PRIVATE_TEXT = ("Junior Glassblower - Ottawa, ON (Hybrid)\n\nRequirements:\n- Glassblowing\n- SQL\n\n"
                "Salary: $45,000 - $55,000 per year.")


def _app_db_path() -> str:
    return get_settings().resolved_database_url.removeprefix("sqlite:///")


def test_a_private_analysis_does_not_enter_the_grid_search_dataset(seeded, monkeypatch):
    from sqlalchemy import select

    # db_table needs a database with exactly one user, so take Ben out of this test database.
    ben = seeded.scalar(select(User).where(User.email == "ben.demo@example.com"))
    seeded.delete(ben)
    seeded.commit()

    # Read the path before db_table runs: it changes DATABASE_URL, so the settings would point at its copy.
    db_path = _app_db_path()
    # db_table sets DATABASE_URL and clears the settings cache to read its copy. Put both back afterwards.
    monkeypatch.setenv("DATABASE_URL", get_settings().DATABASE_URL)
    try:
        before = gs.db_table(db_path)
        ana = seeded.scalar(select(User).where(User.email == "ana.demo@example.com"))
        analyze_private(seeded, ana, PRIVATE_TEXT, None, None)  # stored with scope=private and owner=Ana
        after = gs.db_table(db_path)
    finally:
        get_settings.cache_clear()
    assert len(after["set_id"]) == len(before["set_id"]), (
        "the dataset grew after a private analysis: a private posting entered the training data")
