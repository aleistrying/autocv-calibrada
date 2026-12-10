"""The feed lists a catalogue loaded privately for one user (and only for that user), never "Check a job"
analyses, and is empty for a user with no confirmed fact (no CV yet)."""

from sqlalchemy import select

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.models import Fact, Posting, User
from backend.app.services import jobs as jobs_service


def _user(session, email) -> User:
    return session.scalar(select(User).where(User.email == email))


def _copy(session, src: Posting, owner: User, source: str, suffix: str) -> Posting:
    p = Posting(scope="private", owner_user_id=owner.id, source=source, source_id=f"{src.source_id}#{suffix}",
                title=src.title + " (own copy)", company=src.company, city=src.city, work_mode=src.work_mode,
                description=src.description, requirements=src.requirements, published_at=src.published_at,
                content_hash=src.content_hash + suffix)
    session.add(p)
    session.commit()
    return p


def test_own_catalogue_is_listed_for_its_owner_only_and_analyses_stay_out(seeded):
    ana, ben = _user(seeded, "ana.demo@example.com"), _user(seeded, "ben.demo@example.com")
    src = seeded.scalars(select(Posting).where(Posting.scope == "public")).first()
    before = jobs_service.get_feed(seeded, ana, include_blocked=True, limit=500).checked_count
    own = _copy(seeded, src, ana, src.source, "own")
    analysis = _copy(seeded, src, ana, "private", "check")
    feed = jobs_service.get_feed(seeded, ana, include_blocked=True, limit=500)
    ids = {i.posting.id for i in feed.items}
    assert feed.checked_count == before + 1
    assert analysis.id not in ids
    ben_feed = jobs_service.get_feed(seeded, ben, include_blocked=True, limit=500)
    assert own.id not in {i.posting.id for i in ben_feed.items}


def test_feed_is_empty_without_a_confirmed_fact(seeded):
    ben = _user(seeded, "ben.demo@example.com")
    assert jobs_service.get_feed(seeded, ben).items, "Ben's seeded feed has items (the case must exist)"
    for f in seeded.scalars(select(Fact).where(Fact.user_id == ben.id)):
        f.confirmed = False
    seeded.commit()
    feed = jobs_service.get_feed(seeded, ben)
    assert feed.items == [] and feed.checked_count == 0
