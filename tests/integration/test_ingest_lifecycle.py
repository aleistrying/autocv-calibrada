"""Dedupe, repost lineage, lifecycle (2 misses on different days -> gone), failed fetch != miss, migrations."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from backend.app.models import Posting, PostingChunk
from ingest.contracts import RawPosting
from ingest.pipeline import run_source
from ingest.sources.fixture import FixtureSource

DAY1 = datetime(2026, 12, 1, 9, tzinfo=UTC)


class ListSource:
    """Test adapter returning a fixed list, or raising to simulate a failed fetch."""

    name = "listsrc"

    def __init__(self, postings=None, fail=False):
        self.postings, self.fail = postings or [], fail

    def fetch(self):
        if self.fail:
            raise TimeoutError("board did not answer")
        return self.postings

    def health(self):
        return {"ok": not self.fail}


def raw(sid: str, title: str = "Data Analyst", company: str = "Acme", body: str = "SQL and Power BI.") -> RawPosting:
    return RawPosting(source="listsrc", source_id=sid, title=title, company=company, location_text="Ottawa, ON",
                      description_html=f"<p>{body}</p><p>Requirements:</p><ul><li>Strong SQL skills</li></ul>",
                      published_at=DAY1)


def status(session, sid):
    return session.scalar(select(Posting).where(Posting.source_id == sid))


def test_fixture_ingest_dedupes_and_links_reposts(session):
    run = run_source(session, FixtureSource(now=DAY1), DAY1)
    assert run.status == "ok" and run.counts["fetched"] == 40
    assert run.counts["new"] == 38 and run.counts["duplicates"] == 2
    assert session.scalar(select(func.count()).select_from(Posting)) == 38
    repost = status(session, "fx-040")
    assert repost.quality["repost_of"] == status(session, "fx-012").id and repost.status == "active"
    assert session.scalar(select(func.count()).select_from(PostingChunk)) >= 38
    again = run_source(session, FixtureSource(now=DAY1), DAY1)
    assert again.counts["unchanged"] == 38 and again.counts["new"] == 0


def test_gone_after_two_successful_misses_on_different_days(session):
    run_source(session, ListSource([raw("a"), raw("b", title="BI Analyst")]), DAY1)
    run_source(session, ListSource([raw("a")]), DAY1 + timedelta(days=1))
    assert status(session, "b").status == "active" and status(session, "b").misses == 1
    run_source(session, ListSource([raw("a")]), DAY1 + timedelta(days=1, hours=5))  # same day: not a 2nd miss
    assert status(session, "b").misses == 1
    run = run_source(session, ListSource([raw("a")]), DAY1 + timedelta(days=2))
    assert status(session, "b").status == "gone" and run.counts["gone"] == 1
    run_source(session, ListSource([raw("a"), raw("b", title="BI Analyst")]), DAY1 + timedelta(days=3))
    assert status(session, "b").status == "active" and status(session, "b").misses == 0  # came back


def test_failed_fetch_is_not_a_miss(session):
    run_source(session, ListSource([raw("a")]), DAY1)
    for day in (1, 2, 3):
        run = run_source(session, ListSource(fail=True), DAY1 + timedelta(days=day))
        assert run.status == "failed" and "TimeoutError" in run.error
    assert status(session, "a").status == "active" and status(session, "a").misses == 0


def test_requirements_are_extracted_once_per_content_hash(session):
    run_source(session, ListSource([raw("a")]), DAY1)
    first = status(session, "a").requirements
    assert first["must_skills"] == ["sql"]
    run_source(session, ListSource([raw("a"), raw("c", company="Other Co")]), DAY1)
    assert status(session, "c").requirements is not None


def test_same_content_hash_never_calls_the_llm_twice(session, monkeypatch):
    """Counts real extraction calls: a posting whose content matches one already extracted reuses it."""
    import ai.extract

    calls = []
    real = ai.extract.extract_requirements
    monkeypatch.setattr(ai.extract, "extract_requirements", lambda text, session=None: calls.append(text) or
                        real(text, session=session))
    run_source(session, ListSource([raw("a"), raw("b", body="Python and Django.")]), DAY1)
    assert len(calls) == 2  # two different contents
    run_source(session, ListSource([raw("a"), raw("b", body="Python and Django.")]), DAY1 + timedelta(hours=1))
    assert len(calls) == 2  # unchanged postings are not extracted again
    # "a" is edited so its content now equals "b": its requirements are cleared, then reused from "b".
    run_source(session, ListSource([raw("a", body="Python and Django."), raw("b", body="Python and Django.")]),
               DAY1 + timedelta(hours=2))
    assert len(calls) == 2
    assert status(session, "a").content_hash == status(session, "b").content_hash
    assert status(session, "a").requirements == status(session, "b").requirements
    # A different content is still extracted.
    run_source(session, ListSource([raw("d", body="Excel and Tableau.")]), DAY1 + timedelta(hours=3))
    assert len(calls) == 3


def test_migrations_from_scratch_match_models(clean_db):
    """alembic upgrade head on an empty database, then autogenerate must find no differences."""
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext

    from backend.app.config import REPO_ROOT
    from backend.app.db import Base, get_engine

    Base.metadata.drop_all(get_engine())
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    command.upgrade(cfg, "head")
    with get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
