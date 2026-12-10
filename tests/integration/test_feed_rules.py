"""Feed rules through the API: each filter does what its name says, sorting holds, and UNKNOWN jobs reach the feed.

Every test first checks that the demo data actually contains the case it is about. A test that passes on an
empty list proves nothing.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.models import Match, Posting, User
from backend.app.services import jobs as jobs_service


def _ana(session) -> User:
    return session.scalar(select(User).where(User.email == "ana.demo@example.com"))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _parse(value: str) -> datetime:
    return _aware(datetime.fromisoformat(value.replace("Z", "+00:00")))


def test_posted_window_drops_postings_older_than_the_window(seeded):
    """The demo postings are all recent, so make one 40 days old in the test database and check the filter."""
    user = _ana(seeded)
    match = seeded.scalar(select(Match).where(Match.user_id == user.id,
                                              Match.result["eligibility"].as_string() == "PASS",
                                              Match.result["fit_label"].as_string() == "strong"))
    assert match is not None, "the demo data needs a strong PASS match for Ana"
    old = seeded.get(Posting, match.posting_id)
    old.published_at = datetime.now(UTC) - timedelta(days=40)
    seeded.commit()

    everything = {i.posting.id for i in jobs_service.get_feed(seeded, user, limit=1000).items}
    within_7 = {i.posting.id for i in jobs_service.get_feed(seeded, user, posted_within_days=7, limit=1000).items}
    assert old.id in everything, "a saved preference alone must not hide an old but open posting"
    assert old.id not in within_7
    assert within_7 <= everything


def test_city_filter_keeps_that_city_or_remote(client, ana):
    items = client.get("/v1/jobs/feed?city=Ottawa&include_blocked=true", headers=ana).json()["items"]
    assert items, "the demo data should have Ottawa postings"
    for item in items:
        posting = item["posting"]
        assert (posting["city"] or "").lower() == "ottawa" or posting["work_mode"] == "remote", posting


def test_education_filter_hides_jobs_that_need_a_higher_degree(client, ana, seeded):
    """Ana's demo feed has jobs that require a bachelor degree; a diploma-only filter must hide them."""
    unfiltered = client.get("/v1/jobs/feed?include_blocked=true", headers=ana).json()["items"]
    needs_bachelor = [i for i in unfiltered if seeded.get(Posting, i["posting"]["id"]).requirements.get(
        "education_min") == "bachelor"]
    assert needs_bachelor, "the demo data needs a job that requires a bachelor degree"

    with_diploma = client.get("/v1/jobs/feed?education=diploma&include_blocked=true", headers=ana).json()["items"]
    shown = {i["posting"]["id"] for i in with_diploma}
    assert not shown & {i["posting"]["id"] for i in needs_bachelor}


def test_sort_by_date_is_newest_first(client, ana):
    items = client.get("/v1/jobs/feed?sort=date", headers=ana).json()["items"]
    dates = [_parse(i["posting"]["published_at"]) for i in items if i["posting"]["published_at"]]
    assert len(dates) >= 2, "the demo feed needs at least two dated postings to check the order"
    assert dates == sorted(dates, reverse=True)


def test_unknown_job_reaches_the_feed_and_is_not_hidden(seeded):
    """UNKNOWN means 'ask the user'. A strong or possible UNKNOWN job must be in the feed, not treated as a FAIL."""
    user = _ana(seeded)
    match = seeded.scalar(select(Match).where(
        Match.user_id == user.id, Match.result["eligibility"].as_string() == "PASS",
        Match.result["fit_label"].as_string() == "strong"))
    assert match is not None, "the demo data needs a strong PASS match for Ana"
    posting_id = match.posting_id

    # Make that one match UNKNOWN in the test database only, then check the feed.
    match.result = {**match.result, "eligibility": "UNKNOWN"}
    seeded.commit()
    shown = {item.posting.id for item in jobs_service.get_feed(seeded, user, limit=1000).items}
    assert posting_id in shown


def test_changing_the_scorer_changes_the_profile_hash(seeded, monkeypatch):
    """The cache must not serve matches computed by another scorer: the hash has to move with it."""
    user = _ana(seeded)
    before = jobs_service.profile_hash(jobs_service.profile_view(seeded, user))
    monkeypatch.setattr(jobs_service, "active_scorer_name", lambda: "some-other-scorer")
    after = jobs_service.profile_hash(jobs_service.profile_view(seeded, user))
    assert before != after


def test_job_without_skill_evidence_ranks_after_jobs_with_evidence(seeded):
    """Missing evidence counts against a job: flag the best PASS match as having no skills to check, and the
    feed must move it behind every job of its label that has evidence, and Today's 3 data (skill_evidence)
    must say so. Without the flag it would stay first."""
    user = _ana(seeded)
    before = jobs_service.get_feed(seeded, user, limit=1000).items
    top = before[0]
    assert top.match.skill_evidence and len(before) > 2, "the demo data needs a feed with a clear first job"
    row = seeded.scalar(select(Match).where(Match.user_id == user.id, Match.posting_id == top.posting.id))
    row.result = {**row.result, "skill_evidence": False}
    seeded.commit()

    after = jobs_service.get_feed(seeded, user, limit=1000).items
    flagged_at = next(n for n, i in enumerate(after) if i.posting.id == top.posting.id)
    assert after[flagged_at].match.skill_evidence is False
    label = after[flagged_at].match.fit_label
    behind = [i for i in after[flagged_at + 1:] if i.match.fit_label == label]
    assert all(not i.match.skill_evidence for i in behind), "a job with evidence ranks after one without"
    ahead = [i for i in after[:flagged_at] if i.match.fit_label == label]
    assert ahead, "the flagged job should have moved behind at least one job of its label that has evidence"
    assert all(i.match.skill_evidence for i in ahead if i.posting.id != top.posting.id)
