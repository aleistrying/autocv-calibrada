"""Daily per-user ingest with the fixture source: queries from users' titles and accepted roles, the query
filter, per-user scoring and the configured cap."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

import ingest.alerts.slack as slack
from backend.app.config import get_settings
from backend.app.models import Match, Posting, Preferences, SuggestedTitle, User
from ingest.scheduler import run_daily
from ingest.sources.fixture import FixtureSource


@pytest.fixture
def quiet_slack(monkeypatch):
    monkeypatch.setattr(slack, "send", lambda text, payload=None: {"sent": False, "logged": True})


def test_daily_run_builds_user_queries_filters_and_scores_per_user(clean_db, session, quiet_slack, monkeypatch):
    """No postings yet; two users with titles. With the query filter on, only fixture jobs that match a query are
    stored, then both users are scored and the run reports how many new jobs each user's queries found."""
    ana = User(email="a@example.com", display_name="A", auth_provider="password")
    ben = User(email="b@example.com", display_name="B", auth_provider="password")
    session.add_all([ana, ben])
    session.flush()
    session.add_all([Preferences(user_id=ana.id, target_titles=["Data Analyst"], locations=["Ottawa, ON"],
                                 work_modes=[], hard_constraints=[]),
                     Preferences(user_id=ben.id, target_titles=["Paralegal"], locations=[], work_modes=[],
                                 hard_constraints=[]),
                     SuggestedTitle(user_id=ana.id, title="Financial Analyst", title_key="financial analyst",
                                    source="taxonomy", status="accepted", why=""),
                     SuggestedTitle(user_id=ben.id, title="Law Clerk", title_key="law clerk", source="taxonomy",
                                    status="dismissed", why="")])
    session.commit()
    monkeypatch.setenv("INGEST_QUERY_FILTER", "true")
    get_settings.cache_clear()
    try:
        day = datetime.now(UTC)
        out = run_daily(session, [FixtureSource(now=day)], day - timedelta(minutes=1))
    finally:
        monkeypatch.delenv("INGEST_QUERY_FILTER")
        get_settings.cache_clear()

    titles = sorted(session.scalars(select(Posting.title)))
    # Data Analyst (Ottawa + remote), Insurance Data Analyst (remote), Financial Analyst (Ana's accepted role),
    # Paralegal (Ben). Not Law Clerk: Ben dismissed it.
    assert titles == ["Data Analyst", "Data Analyst, Public Health", "Financial Analyst", "Insurance Data Analyst",
                      "Paralegal"]
    run = out["runs"][0]
    assert run.status == "ok" and run.counts["skipped_off_query"] == 35 and run.counts["new"] == 5
    assert out["queries"]["queries_count"] == 3 and out["queries"]["queries_dropped"] == 0
    assert out["queries"]["new_per_user"] == {ana.id: 4, ben.id: 1}
    per_user = dict(session.execute(select(Match.user_id, func.count()).group_by(Match.user_id)).all())
    assert per_user == {ana.id: 5, ben.id: 5}  # each user scored against every stored posting

    # A second run stores nothing new and marks nothing gone (filtered postings still count as seen).
    again = run_daily(session, [FixtureSource(now=day)], day)
    assert again["runs"][0].counts["gone"] == 0
    assert session.scalar(select(func.count()).select_from(Posting)) >= 5


def test_query_cap_comes_from_config(clean_db, session, quiet_slack, monkeypatch):
    u = User(email="c@example.com", display_name="C", auth_provider="password")
    session.add(u)
    session.flush()
    session.add(Preferences(user_id=u.id, target_titles=["Data Analyst", "Paralegal", "Welder"],
                            locations=["Ottawa, ON", "Toronto, ON"], work_modes=[], hard_constraints=[]))
    session.commit()
    monkeypatch.setenv("INGEST_MAX_QUERIES_PER_RUN", "2")
    get_settings.cache_clear()
    try:
        out = run_daily(session, [FixtureSource()])
    finally:
        monkeypatch.delenv("INGEST_MAX_QUERIES_PER_RUN")
        get_settings.cache_clear()
    assert out["queries"]["queries_count"] == 2 and out["queries"]["queries_dropped"] == 4
    # The filter is off by default, so the whole fixture catalog is still stored.
    assert out["runs"][0].counts["skipped_off_query"] == 0 and out["runs"][0].counts["new"] == 38
