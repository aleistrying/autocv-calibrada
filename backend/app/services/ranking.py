"""Background ranking: score a user's postings in a thread while the feed already shows what has been found.

Why: scoring a 3,000-posting catalogue takes 1-2 minutes, and a save or a feed load must not wait for it.
- One job per user at a time, in this process (a thread; no queue, works on SQLite and Postgres). A new job for the
  same user supersedes the running one: the old thread stops at its next batch and writes nothing more.
- Postings are visited most-likely-first (`priority_order`), and each batch of 100 is committed, so strong matches
  reach the feed within seconds.
- Status lives in memory (`_jobs`), per process. A restart forgets it; the next feed or status request sees stale
  matches and starts a new job. With several workers each one keeps its own status and could start its own job
  for the same user (the writes are idempotent upserts, so this only wastes work).
- The status the client may read is a coarse `stage`, never a count, a total or a percentage: the user must not
  learn how many postings we hold. The thresholds that pick the stage stay in this file.
- The scores are the ones `jobs.rescore_user` has always produced (same scorer, fitted on the whole set).
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai.rag import visible_clause
from backend.app.config import get_settings
from backend.app.db import SessionLocal
from backend.app.models import Application, Match, Posting, Preferences, SuggestedTitle, User
from backend.app.observability import log_event
from backend.app.services import jobs
from ml.contracts import MatchResult, PostingView, ProfileView
from ml.roles import title_matches
from ml.scorers import held_skills, title_words

BATCH_SIZE = 100
TOP_PICKS = 3  # strong/possible matches that make "top picks ready"
MANY = 12  # strong/possible matches that count as "a lot"


class Superseded(Exception):
    """Raised inside a job's batch write when a newer job for the same user took over."""


@dataclass
class _Job:
    cancel: threading.Event = field(default_factory=threading.Event)
    write_lock: threading.Lock = field(default_factory=threading.Lock)
    good: int = 0  # strong/possible, not blocked: kept server-side, never sent
    finished: bool = False
    first: set[int] = field(default_factory=set)  # postings someone is looking at: scored before everything else
    thread: threading.Thread | None = None


_jobs: dict[int, _Job] = {}
_fresh: dict[int, tuple] = {}  # user id -> (profile hash, catalogue stamp) at the last check that found nothing stale
_lock = threading.Lock()
_ensure_lock = threading.Lock()  # one stale-check-then-start at a time (see ensure)


def priority_order(profile: ProfileView, views: list[PostingView], first: set[int] = frozenset()) -> list[int]:
    """Posting ids, most likely to match first, from cheap signals only (no embeddings, no scorer):
    1. the title contains every word of one of the user's target titles (ml/roles.py title_matches);
    2. share of the target titles' words found in the posting title;
    3. how many of the user's skills the posting asks for (must skills, then nice skills);
    postings in `first` (an open job drawer) go before all of these; ties keep the catalogue order, so the result
    is deterministic."""
    targets = [set(title_words(t)) for t in profile.target_titles]
    skills = held_skills(profile)

    def key(item: tuple[int, PostingView]):
        index, p = item
        words = set(title_words(p.title))
        exact = any(title_matches(t, p.title) for t in profile.target_titles)
        overlap = max((len(t & words) / len(t) for t in targets if t), default=0.0)
        asked = {s.lower() for s in [*p.requirements.must_skills, *p.requirements.nice_skills]}
        return (p.id not in first, not exact, -overlap, -len(asked & skills), index)

    return [p.id for _, p in sorted(enumerate(views), key=key)]


def _is_good(r: MatchResult) -> bool:
    return r.fit_label in ("strong", "possible") and r.eligibility != "FAIL"


def _run(user_id: int, job: _Job, previous: _Job | None = None) -> None:
    # One ranking per user at a time: a superseded job stops at its next batch write, and the new one waits for
    # that before loading anything, so two never hold the catalogue in memory together on a small server.
    if previous is not None and previous.thread is not None:
        previous.thread.join(timeout=60)
    if job.cancel.is_set():
        with _lock:
            if _jobs.get(user_id) is job:
                del _jobs[user_id]
        return
    session = SessionLocal()
    try:
        user = session.get(User, user_id)

        @contextmanager
        def guard():  # the check and the commit are one step, so a superseded job can never overwrite a newer one
            with job.write_lock:
                if job.cancel.is_set():
                    raise Superseded
                yield

        def on_batch(batch: list[MatchResult]) -> None:
            job.good += sum(_is_good(r) for r in batch)
            if job.cancel.is_set():  # superseded: stop now instead of scoring the rest for nothing
                raise Superseded

        jobs.rescore_user(session, user, priority=lambda pr, v: priority_order(pr, v, job.first),
                          write_guard=guard, on_batch=on_batch)
        session.commit()
        job.finished = True
    except Superseded:
        session.rollback()
    except Exception as exc:  # the next feed or status request starts a new job
        session.rollback()
        log_event("ranking.failed", level="error", error_type=type(exc).__name__)
    finally:
        session.close()
        with _lock:
            if _jobs.get(user_id) is job and not job.finished:
                del _jobs[user_id]  # failed: forget it, so staleness starts a fresh one


def _stored_good(user_id: int) -> int:
    """Strong/possible matches already stored for the user (from before this job): the Radar still shows them, so
    the job starts with the top picks counted as ready instead of showing a "finding" screen over real cards."""
    with SessionLocal() as s:
        rows = s.execute(select(Match.result).where(Match.user_id == user_id))
        return sum(_is_good(MatchResult(**r)) for (r,) in rows)


def start(user_id: int, first: set[int] = frozenset()) -> None:
    """Start a ranking job for the user, superseding the running one."""
    seed = _stored_good(user_id)
    with _lock:
        old = _jobs.get(user_id)
        job = _jobs[user_id] = _Job(first=set(first) | (old.first if old and not old.finished else set()))
        job.good = seed
    if old is not None:
        with old.write_lock:  # a batch being committed finishes first
            old.cancel.set()
    job.thread = threading.Thread(target=_run, args=(user_id, job, old), name=f"ranking-{user_id}", daemon=True)
    job.thread.start()


def save_done(user_id: int) -> None:
    """After a save: rank in the background (never inline). With BACKGROUND_RANKING off, nothing happens here and
    the next feed load scores synchronously, as before."""
    if get_settings().BACKGROUND_RANKING:
        start(user_id)


def score_first(session: Session, user: User, posting_id: int, wait_s: float = 20.0) -> MatchResult | None:
    """The posting's match for the current profile, scored first by the ranking job (started or restarted for it).
    None if the job did not get to it within `wait_s`; the caller then shows the previous match."""
    import time

    job = _running(user.id)
    if job is None or posting_id not in job.first:
        start(user.id, {posting_id})
    phash = jobs.profile_hash(jobs.profile_view(session, user))
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        session.expire_all()
        m = session.scalar(select(Match).where(Match.user_id == user.id, Match.posting_id == posting_id))
        if m is not None and m.profile_hash == phash:
            return MatchResult(**m.result)
        time.sleep(0.25)
    return None


def _catalogue_stamp(session: Session, user: User) -> tuple:
    """Changes when a posting visible to the user is added, removed, closed or refreshed by the daily ingest."""
    return tuple(session.execute(select(func.count(), func.max(Posting.id), func.max(Posting.last_seen))
                                 .where(*visible_clause(user.id))).one())


def _running(user_id: int) -> _Job | None:
    with _lock:
        job = _jobs.get(user_id)
    return job if job is not None and not job.finished else None


def ensure(session: Session, user: User) -> _Job | None:
    """The running job, or a new one if some match is stale (profile changed, new postings, process restarted)."""
    job = _running(user.id)
    if job is not None:
        return job
    with _ensure_lock:  # the Radar fires the feed and the status together: without this each one starts a job
        job = _running(user.id)
        if job is not None:
            return job
        return _start_if_stale(session, user)


def _start_if_stale(session: Session, user: User) -> _Job | None:
    # A user with no confirmed fact has nothing to rank yet (the Radar sends them to the Profile): no job.
    profile = jobs.profile_view(session, user)
    if not profile.facts:
        return None
    # "Nothing stale" is remembered against what the answer depends on (the profile and the visible postings), so
    # the 2-second polling does not load every posting and match each time (about 0.5 s on 3,000 postings).
    stamp = (jobs.profile_hash(profile), _catalogue_stamp(session, user))
    if _fresh.get(user.id) == stamp:
        return None
    if jobs.matches_stale(session, user):
        _fresh.pop(user.id, None)
        start(user.id)
        return _running(user.id)
    _fresh[user.id] = stamp
    return None


# The built feed, kept per user for FEED_TTL_S. Building it reads every stored match of the user (3,000+ rows for
# a large catalogue), so a reload or the next visit answers from here instead. The key holds everything the feed
# depends on (profile, preferences, visible postings, applications, accepted roles, the filters), so any change
# is a new key and a stale feed is never served; nothing has to invalidate it. While a ranking runs nothing is
# cached, because the stored matches are still being replaced.
FEED_TTL_S = 2 * 3600
_feed_cache: dict[int, tuple[tuple, float, object]] = {}  # user id -> (key, built at, FeedOut)


def _feed_key(session: Session, user: User, args: tuple) -> tuple:
    apps = session.execute(select(func.count(), func.max(Application.updated_at))
                           .where(Application.user_id == user.id)).one()
    roles = session.execute(select(func.count(), func.max(SuggestedTitle.id))
                            .where(SuggestedTitle.user_id == user.id, SuggestedTitle.status == "accepted")).one()
    prefs_at = session.scalar(select(Preferences.updated_at).where(Preferences.user_id == user.id))
    return (jobs.profile_hash(jobs.profile_view(session, user)), _catalogue_stamp(session, user), tuple(apps),
            tuple(roles), prefs_at, args)


def feed(session: Session, user: User, *args):
    """The Radar's feed: what is scored for the current profile now, and a job started if the rest is missing."""
    if not get_settings().BACKGROUND_RANKING:
        return jobs.get_feed(session, user, *args)
    ensure(session, user)
    if _running(user.id) is not None:
        return jobs.get_feed(session, user, *args, background=True)
    key = _feed_key(session, user, args)
    hit = _feed_cache.get(user.id)
    if hit and hit[0] == key and time.monotonic() - hit[1] < FEED_TTL_S:
        return hit[2].model_copy(deep=True)
    out = jobs.get_feed(session, user, *args, background=True)
    if _running(user.id) is None:  # a ranking that started meanwhile makes this feed provisional
        _feed_cache[user.id] = (key, time.monotonic(), out.model_copy(deep=True))
    return out


def status(session: Session, user: User) -> dict:
    """{"state": idle|ranking|ready, "top_picks_ready": bool, "stage": sorting|some|enough|many|done}.
    Only these three fields, no numbers. `idle`: nothing has been ranked in this process and nothing is stale."""
    if not get_settings().BACKGROUND_RANKING:
        return {"state": "idle", "top_picks_ready": True, "stage": "done"}
    job = ensure(session, user)
    if job is None:
        with _lock:
            known = user.id in _jobs
        return {"state": "ready" if known else "idle", "top_picks_ready": True, "stage": "done"}
    stage = "sorting" if job.good == 0 else "some" if job.good < TOP_PICKS else "enough" if job.good < MANY else "many"
    return {"state": "ranking", "top_picks_ready": job.good >= TOP_PICKS, "stage": stage}
