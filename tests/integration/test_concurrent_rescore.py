"""Regression: two feed loads of the same user rescore at the same time (the deck's iframe plus another tab). Both
read "no match yet" for a posting, both write it; the second write used to fail on uq_matches_user_posting
(IntegrityError) and the feed answered 500."""

from sqlalchemy import delete, func, select

from backend.app.db import SessionLocal
from backend.app.models import Match
from backend.app.services import jobs
from evals.sandbox import user_by_key


def test_two_interleaved_rescores_of_one_user_both_succeed(seeded, monkeypatch):
    ana = user_by_key(seeded, "ana")
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    first, second = SessionLocal(), SessionLocal()
    real_score_many = jobs.score_many
    state = {"raced": False}

    def racing_score_many(profile, views):
        # The second request has already read "no matches"; the first one now rescores and commits in between.
        if not state["raced"]:
            state["raced"] = True
            assert jobs.rescore_user(first, user_by_key(first, "ana")) > 0
            first.commit()
        return real_score_many(profile, views)

    monkeypatch.setattr(jobs, "score_many", racing_score_many)
    try:
        n = jobs.rescore_user(second, user_by_key(second, "ana"))
        second.commit()
    finally:
        first.close()
        second.close()
    assert state["raced"] and n > 0
    seeded.expire_all()
    rows = seeded.scalar(select(func.count()).select_from(Match).where(Match.user_id == ana.id))
    assert rows == n  # one row per posting, no duplicates
