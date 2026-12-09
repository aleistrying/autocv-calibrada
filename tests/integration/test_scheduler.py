"""Daily job: idempotent when run twice, failure alert for a failed source, digest lists only new postings."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

import ingest.alerts.slack as slack
from backend.app.config import get_settings
from backend.app.models import Posting
from ingest.scheduler import run_daily
from ingest.sources.fixture import FixtureSource


class BrokenSource:
    name = "greenhouse:broken"
    token = "broken"

    def fetch(self):
        raise TimeoutError("board did not answer")

    def health(self):
        return {"ok": False}


@pytest.fixture
def sent(monkeypatch):
    """Capture every Slack message instead of logging it. Ana is the operator; Ben is not."""
    monkeypatch.setenv("ADMIN_EMAILS", "ana.demo@example.com")
    get_settings.cache_clear()
    messages: list[str] = []
    def capture(text, payload=None):
        messages.append(text)
        return {"sent": False, "logged": True}

    monkeypatch.setattr(slack, "send", capture)
    return messages


def test_run_daily_twice_adds_nothing_and_alerts_each_time(seeded, sent):
    before = seeded.scalar(select(func.count()).select_from(Posting))
    day = datetime.now(UTC)
    first = run_daily(seeded, [FixtureSource(now=day), BrokenSource()], day)
    second = run_daily(seeded, [FixtureSource(now=day), BrokenSource()], day + timedelta(hours=1))

    assert seeded.scalar(select(func.count()).select_from(Posting)) == before  # no duplicates
    assert [r.status for r in first["runs"]] == ["ok", "failed"] == [r.status for r in second["runs"]]
    alerts = [m for m in sent if m.startswith("AutoCV Calibrada ingest:")]
    assert len(alerts) == 2 and "greenhouse:broken: TimeoutError: board did not answer" in alerts[0]
    # Nothing was first seen in either run, so no digest repeats a job.
    digests = [m for m in sent if m.startswith("AutoCV Calibrada for")]
    assert digests and all("no strong matches today" in m for m in digests)


def test_digest_without_since_lists_the_feed_and_with_since_only_new_postings(seeded, sent):
    slack.send_daily_digests(seeded)
    ana_all = next(m for m in sent if m.startswith("AutoCV Calibrada for Ana"))
    assert "matches from" in ana_all  # Ana has strong/possible fixture matches

    sent.clear()
    slack.send_daily_digests(seeded, since=datetime.now(UTC) + timedelta(days=1))
    assert all("no strong matches today" in m for m in sent)


def test_no_alert_when_every_source_is_ok(seeded, sent):
    result = run_daily(seeded, [FixtureSource()])
    assert result["alert"] is None and not any(m.startswith("AutoCV Calibrada ingest:") for m in sent)


class OneJobSource:
    """A new board posting copied from one of Ana's strong fixture matches (new title, so not a duplicate)."""

    name = "listsrc"

    def __init__(self, posting: Posting):
        self.posting = posting

    def fetch(self):
        from ingest.contracts import RawPosting

        p = self.posting
        return [RawPosting(source="listsrc", source_id="new-1", title=f"{p.title} II", company=p.company,
                           location_text=p.location_text, description_html=f"<p>{p.description}</p>",
                           published_at=datetime.now(UTC))]

    def health(self):
        return {"ok": True}


def test_a_new_strong_match_appears_in_the_digest_once(seeded, sent):
    from backend.app.models import User
    from backend.app.services.jobs import get_feed

    ana = seeded.scalar(select(User).where(User.display_name.like("Ana%")))
    top = get_feed(seeded, ana, limit=1).items[0]
    source = OneJobSource(seeded.get(Posting, top.posting.id))

    run_daily(seeded, [source])
    ana_digest = next(m for m in sent if m.startswith("AutoCV Calibrada for Ana"))
    assert f"{top.posting.title} II at {top.posting.company}" in ana_digest

    sent.clear()
    run_daily(seeded, [source])  # same posting again: unchanged, so not repeated
    ana_digest = next(m for m in sent if m.startswith("AutoCV Calibrada for Ana"))
    assert "no strong matches today" in ana_digest


def test_a_non_admin_user_never_gets_a_digest_on_the_shared_webhook(seeded, sent):
    run_daily(seeded, [FixtureSource(), BrokenSource()])
    digests = [m for m in sent if m.startswith("AutoCV Calibrada for")]
    assert len(digests) == 1 and digests[0].startswith("AutoCV Calibrada for Ana")
    assert not any("Ben" in m for m in sent)  # Ben's name and matches never reach the channel
    assert any(m.startswith("AutoCV Calibrada ingest:") for m in sent)  # the failure alert still goes out


def test_no_admins_means_no_digests(seeded, sent, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "")
    get_settings.cache_clear()
    assert slack.send_daily_digests(seeded) == [] and sent == []
