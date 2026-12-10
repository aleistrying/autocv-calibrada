"""Feed assembly, job detail, scoring cache (matches table) and private "Check a job" analyses."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai.embedding_cache import embed_cached
from ai.embeddings import embed_key
from ai.rag import visible_clause
from backend.app.config import get_settings
from backend.app.db import is_postgres
from backend.app.errors import AppError
from backend.app.models import (
    Application,
    Fact,
    FactEmbedding,
    IngestRun,
    Match,
    Posting,
    Preferences,
    SuggestedTitle,
    User,
)
from backend.app.observability import log_event, timed
from backend.app.schemas import FeedItem, FeedOut, MatchedViaOut, PostingOut
from backend.app.services import rerank
from backend.app.services.fact_dates import dates_from_quote
from backend.app.shared import as_utc
from ingest.contracts import Requirements
from ml.contracts import FactView, MatchResult, PostingView, ProfileView
from ml.roles import title_key, title_matches
from ml.score import LABEL_RULES_VERSION, active_scorer_name, load_learned, score_many
from ml.scorers import embedding_texts, per_year

SORTS = {"fit", "date", "salary"}


# ------------------------------------------------------------------ views
def get_preferences(session: Session, user: User) -> Preferences:
    prefs = session.get(Preferences, user.id)
    if prefs is None:
        # A new user's first page load sends several requests at once (feed, profile, ...), and each one
        # creates the empty row here. The savepoint lets the losers of that race read the winner's row
        # instead of failing with a 500 on the unique user_id.
        try:
            with session.begin_nested():
                prefs = Preferences(user_id=user.id, target_titles=[], locations=[], work_modes=[],
                                    hard_constraints=[])
                session.add(prefs)
        except IntegrityError:
            prefs = session.get(Preferences, user.id, populate_existing=True)
            if prefs is None:
                raise
    return prefs


def accepted_suggested_titles(session: Session, user: User) -> list[str]:
    """The suggested roles this user accepted, oldest first (services/roles.py owns the rest of the lifecycle)."""
    return list(session.scalars(select(SuggestedTitle.title).where(
        SuggestedTitle.user_id == user.id, SuggestedTitle.status == "accepted").order_by(SuggestedTitle.id)))


def search_titles(own: list[str], accepted: list[str]) -> list[str]:
    """The user's own target titles, then accepted suggestions they do not already list (one entry per title)."""
    out, seen = [], set()
    for t in [*own, *accepted]:
        if t and title_key(t) not in seen:
            seen.add(title_key(t))
            out.append(t)
    return out


def matched_via(own: list[str], accepted: list[str], posting_title: str) -> MatchedViaOut | None:
    """The accepted suggested role a posting was found through: its title matches that role and none of the
    user's own target titles. None for every other posting."""
    if any(title_matches(t, posting_title) for t in own):
        return None
    via = next((t for t in accepted if title_matches(t, posting_title)), None)
    return MatchedViaOut(title=via) if via else None


def fact_end_date(fact) -> date | None:
    """The fact's end date: the stored one (set at extraction or by the user), else the one its quote states.
    Facts saved before the date columns existed have only the quote."""
    return fact.end_date or dates_from_quote(fact.evidence_quote, fact.kind).end_date


def profile_view(session: Session, user: User, today: date | None = None) -> ProfileView:
    """Confirmed, unexpired facts (with embeddings) + preferences."""
    today = today or date.today()
    prefs = get_preferences(session, user)
    active = embed_key()
    rows = session.execute(
        select(Fact, FactEmbedding.embedding, FactEmbedding.embed_model, FactEmbedding.embed_dim)
        .outerjoin(FactEmbedding, FactEmbedding.fact_id == Fact.id)
        .where(Fact.user_id == user.id, Fact.confirmed.is_(True),
               or_(Fact.valid_until.is_(None), Fact.valid_until >= today))
        .order_by(Fact.id)).all()
    facts = [FactView(id=f.id, kind=f.kind, value=f.value, level=f.level, years=f.years,
                      evidence_quote=f.evidence_quote, valid_until=f.valid_until, end_date=fact_end_date(f),
                      embedding=emb if (model, dim) == active else None)  # unlike vectors are never compared:
             for f, emb, model, dim in rows]                            # the scorer embeds the fact itself
    # Accepted suggested roles count as target titles for scoring (direction fit, AI re-rank, digests).
    titles = search_titles(prefs.target_titles or [], accepted_suggested_titles(session, user))
    return ProfileView(user_id=user.id, facts=facts, target_titles=titles,
                       locations=prefs.locations or [], work_modes=prefs.work_modes or [],
                       min_salary_cad=prefs.min_salary_cad, education_level=prefs.education_level,
                       hard_constraints=prefs.hard_constraints or [], posted_within_days=prefs.posted_within_days,
                       degree_strictness=prefs.degree_strictness or "strict", fit_focus=prefs.fit_focus,
                       open_to_relocate=bool(prefs.open_to_relocate), relocate_to=prefs.relocate_to or [])


def posting_view(p: Posting) -> PostingView:
    return PostingView(id=p.id, title=p.title, company=p.company, description=p.description, city=p.city,
                       province=p.province, country=p.country, location_text=p.location_text, work_mode=p.work_mode,
                       salary_min=p.salary_min, salary_max=p.salary_max, salary_unit=p.salary_unit,
                       salary_currency=p.salary_currency, published_at=p.published_at, deadline=p.deadline,
                       status=p.status, requirements=Requirements(**(p.requirements or {})))


def profile_hash(profile: ProfileView) -> str:
    """Changes whenever facts, preferences or the active scorer change (then matches are recomputed)."""
    data = profile.model_dump(mode="json", exclude={"facts": {"__all__": {"embedding"}}})
    learned = load_learned()
    data["_scorer"] = [active_scorer_name(), learned["version"] if learned else None, LABEL_RULES_VERSION]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def visible_postings(session: Session, user: User, active_only: bool = True):
    """Public postings + this user's private ones. Tenant filter lives here, in the query."""
    return select(Posting).where(*visible_clause(user.id, active_only))


def get_visible_posting(session: Session, user: User, posting_id: int) -> Posting:
    posting = session.scalar(visible_postings(session, user, active_only=False).where(Posting.id == posting_id))
    if posting is None:
        raise AppError(404, "not_found", "Job not found.")
    return posting


def saved_posting_ids(session: Session, user: User) -> list[int]:
    """Ids of the jobs the user tracks (saved or applied), in table order: the default set for skill gaps
    (`GET /v1/skills/gaps` and the assistant's skill_gaps tool)."""
    return [pid for (pid,) in session.execute(select(Application.posting_id).where(Application.user_id == user.id))]


# ------------------------------------------------------------------ scoring cache
def warm_embeddings(session: Session, profile: ProfileView, views: list[PostingView]) -> None:
    """Load every vector the scorers will need in one batch (embedding_cache table; the embedder only for misses),
    so scoring reads stored posting vectors from memory instead of embedding postings one call at a time."""
    embed_cached(session, embedding_texts(profile, views))


def upsert_matches(session: Session, rows: list[dict]) -> None:
    """Insert or overwrite (user_id, posting_id) match rows in one statement per batch. Two feed loads of the same
    user (the deck's iframe and another tab) may both find a match missing and both write it: with a plain INSERT
    the second one failed on uq_matches_user_posting and the feed was a 500; here the later write simply wins."""
    if is_postgres(session):
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    for i in range(0, len(rows), 500):
        stmt = insert(Match).values(rows[i:i + 500])
        stmt = stmt.on_conflict_do_update(index_elements=["user_id", "posting_id"],
                                          set_={c: stmt.excluded[c] for c in
                                                ("result", "scorer_version", "profile_hash", "computed_at")})
        session.execute(stmt)


def _rescore_plan(session: Session, user: User, force: bool = False):
    """What a rescore would work on: (profile, profile hash, visible postings, existing matches, stale?)."""
    profile = profile_view(session, user)
    phash = profile_hash(profile)
    postings = session.scalars(visible_postings(session, user)).all()
    existing = {m.posting_id: m for m in session.scalars(select(Match).where(Match.user_id == user.id))}
    stale = force or any(m.profile_hash != phash for m in existing.values()) or \
        any(p.id not in existing for p in postings)
    return profile, phash, postings, existing, stale


def matches_stale(session: Session, user: User) -> bool:
    """True when some visible posting has no match for the current profile (so a rescore has work to do)."""
    return _rescore_plan(session, user)[4]


def match_rows(user_id: int, phash: str, results: list[MatchResult]) -> list[dict]:
    now = datetime.now(UTC)
    return [{"user_id": user_id, "posting_id": r.posting_id, "result": r.model_dump(mode="json"),
             "scorer_version": r.scorer_version, "profile_hash": phash, "computed_at": now} for r in results]


def rescore_user(session: Session, user: User, force: bool = False, priority=None, write_guard=None,
                 on_batch=None) -> int:
    """Recompute matches for every visible active posting when the profile or catalog changed.

    Background ranking (services/ranking.py) passes `priority(profile, views) -> posting ids` (the visiting order),
    `write_guard()` (a context manager around each batch commit) and `on_batch(results)`; the scores are the same."""
    profile, phash, postings, existing, stale = _rescore_plan(session, user, force)
    if not stale:
        return 0
    start = time.perf_counter()
    views = [posting_view(p) for p in postings]
    warm_embeddings(session, profile, views)
    if on_batch is None:
        results = score_many(profile, views)
        upsert_matches(session, match_rows(user.id, phash, results))
    else:
        def write(batch: list[MatchResult]) -> None:  # each batch is committed, so the feed can show it at once
            with write_guard():
                upsert_matches(session, match_rows(user.id, phash, batch))
                session.commit()
            on_batch(batch)

        results = score_many(profile, views, order=priority(profile, views), on_batch=write)
    for m in existing.values():  # the rows were written with SQL, not through these objects: reload on next read
        session.expire(m)
    visible_ids = {p.id for p in postings}
    gone_ids = [pid for pid in existing if pid not in visible_ids]
    if gone_ids:
        session.execute(delete(Match).where(Match.user_id == user.id, Match.posting_id.in_(gone_ids)))
    session.flush()
    log_event("score.rescore", duration_ms=(time.perf_counter() - start) * 1000, scored_user_id=user.id,
              postings_count=len(results), removed_count=len(gone_ids), forced=force)
    return len(results)


def rescore_all(session: Session) -> None:
    for user in session.scalars(select(User)).all():
        rescore_user(session, user)


def match_for(session: Session, user: User, posting: Posting) -> MatchResult:
    """Cached match, or a fresh one (for gone postings or postings scored before the last change)."""
    m = session.scalar(select(Match).where(Match.user_id == user.id, Match.posting_id == posting.id))
    if m is not None and m.profile_hash == profile_hash(profile_view(session, user)):
        return MatchResult(**m.result)
    if posting.status == "active" and get_settings().BACKGROUND_RANKING:
        # The job drawer must not wait for the whole catalogue: ask the ranking job to score this posting first,
        # then answer with its fresh match, or the previous one if the job is slower than the wait.
        from backend.app.services import ranking

        fresh = ranking.score_first(session, user, posting.id)
        if fresh is not None:
            return fresh
        if m is not None:
            return MatchResult(**m.result)
    elif posting.status == "active":
        # Stale after a profile change (e.g. an answer from the job drawer): rescore the whole feed once and
        # keep it, instead of scoring the catalog for this one job and throwing it away. On a catalog of 2,000
        # postings that cost about 8 s on every open of the drawer until the next feed load.
        rescore_user(session, user)
        session.commit()
        m = session.scalar(select(Match).where(Match.user_id == user.id, Match.posting_id == posting.id))
        if m is not None:
            return MatchResult(**m.result)
    context = [posting_view(p) for p in session.scalars(visible_postings(session, user)).all()]
    return score_one(session, user, posting, context)


def score_one(session: Session, user: User, posting: Posting, context: list[PostingView]) -> MatchResult:
    others = [c for c in context if c.id != posting.id]
    profile, views = profile_view(session, user), others + [posting_view(posting)]
    warm_embeddings(session, profile, views)
    return score_many(profile, views)[-1]


# ------------------------------------------------------------------ feed
def get_feed(session: Session, user: User, posted_within_days: int | None = None, city: str | None = None,
             work_mode: str | None = None, education: str | None = None, sort: str = "fit",
             include_blocked: bool = False, limit: int | None = None, background: bool = False) -> FeedOut:
    """Capped feed of strong/possible jobs. Never padded with weak jobs; FAIL hidden unless include_blocked.

    `background=True` (the Radar's request, services/ranking.py) never rescores: it lists the matches already stored (a
    posting not rescored yet keeps its previous match, so the Radar is never blank after a save) and answers at once
    while the ranking job is still replacing them.

    Logged as feed.load: filters used (not their values), counts at each step, rank mode, time."""
    if sort not in SORTS:
        raise AppError(422, "validation_error", f"sort must be one of {sorted(SORTS)}")
    filters = [n for n, v in (("posted_within_days", posted_within_days), ("city", city), ("work_mode", work_mode),
                              ("education", education)) if v]
    with timed("feed.load", sort=sort, filters=filters, include_blocked=include_blocked) as log:
        out = _feed(session, user, posted_within_days, city, work_mode, education, sort, include_blocked, limit,
                    background)
        log.update(checked_count=out.checked_count, shown_count=len(out.items), hidden_blocked=out.hidden_blocked,
                   hidden_weak=out.hidden_weak, rank_mode=out.rank_mode, scorer=out.active_scorer)
    return out


def _feed(session: Session, user: User, posted_within_days: int | None, city: str | None, work_mode: str | None,
          education: str | None, sort: str, include_blocked: bool, limit: int | None,
          background: bool = False) -> FeedOut:
    # No confirmed fact yet (no CV): nothing can be matched, so the feed is empty and the Radar sends the user to the
    # CV upload and onboarding, instead of listing jobs scored against an empty profile.
    if not session.scalar(select(exists().where(Fact.user_id == user.id, Fact.confirmed.is_(True)))):
        return FeedOut(items=[], checked_count=0, last_checked_at=None, hidden_blocked=0, hidden_weak=0,
                       active_scorer=active_scorer_name(), rank_mode="rules", rank_note=None)
    if not background:
        rescore_user(session, user)
        session.commit()
    prefs = get_preferences(session, user)
    cap = limit or prefs.feed_cap
    # An explicit "posted within N days" filter drops older postings. The saved preference does not: an old
    # posting that is still open stays in the feed with a small freshness penalty (ml/gates.py posted_window).
    since = datetime.now(UTC) - timedelta(days=posted_within_days) if posted_within_days else None
    stmt = (select(Posting, Match).join(Match, (Match.posting_id == Posting.id) & (Match.user_id == user.id))
            .where(Posting.status == "active",
                   # Public postings, plus a catalogue loaded for this user only. "Check a job" analyses
                   # (source "private") stay out of the feed.
                   or_(Posting.scope == "public",
                       (Posting.scope == "private") & (Posting.owner_user_id == user.id)
                       & (Posting.source != "private"))))
    if city:
        stmt = stmt.where(or_(func.lower(Posting.city) == city.lower(), Posting.work_mode == "remote"))
    if work_mode:
        stmt = stmt.where(Posting.work_mode == work_mode)
    rows = [(p, MatchResult(**m.result)) for p, m in session.execute(stmt).all()
            if since is None or p.published_at is None or as_utc(p.published_at) >= since]
    if education:
        rows = [(p, r) for p, r in rows if (p.requirements or {}).get("education_min") in (None, "none", education)]
    checked = len(rows)
    blocked = [x for x in rows if x[1].eligibility == "FAIL"]
    candidates = rows if include_blocked else [x for x in rows if x[1].eligibility != "FAIL"]
    good = [x for x in candidates if x[1].fit_label in ("strong", "possible")]
    weak = len([x for x in candidates if x[1].fit_label == "weak"])
    # Missing evidence counts against a job: with no hard skill to check, it ranks after every job that has some.
    key = {"fit": lambda x: (x[1].fit_label != "strong", not x[1].skill_evidence, x[1].above_target_level,
                       -x[1].fit),
           "date": lambda x: -(as_utc(x[0].published_at).timestamp() if x[0].published_at else 0),
           "salary": lambda x: -per_year(x[0].salary_max or 0, x[0].salary_unit)}[sort]
    good.sort(key=key)
    # AI re-rank (beta, opt-in): only re-orders the shown jobs of the fit sort; the list itself does not change.
    # With RERANK_SCOPE="wide" (experimental) the judge also sees on-target weak jobs and may show some of them.
    # FAIL rows are never extras, even when include_blocked=true shows them (rerank.wide_extras checks it too).
    weak_rows = [x for x in candidates if x[1].fit_label == "weak" and x[1].eligibility != "FAIL"]
    weak_rows.sort(key=key)
    ranked = rerank.apply(session, user, prefs, good, weak_rows) if sort == "fit" else rerank.Reranked(good)
    apps = dict(session.execute(select(Application.posting_id, Application.status)
                                .where(Application.user_id == user.id)).all())
    own, accepted = prefs.target_titles or [], accepted_suggested_titles(session, user)
    items = [FeedItem(posting=PostingOut.model_validate(p), match=r, application_status=apps.get(p.id),
                      ai_rerank=ranked.ai.get(p.id), matched_via=matched_via(own, accepted, p.title))
             for p, r in ranked.rows[:cap]]
    last = session.scalar(select(func.max(IngestRun.finished_at)).where(IngestRun.status == "ok"))
    return FeedOut(items=items, checked_count=checked, last_checked_at=last,
                   hidden_blocked=0 if include_blocked else len(blocked), hidden_weak=weak - ranked.extra_shown,
                   active_scorer=active_scorer_name(), rank_mode=ranked.mode, rank_note=ranked.note)


# ------------------------------------------------------------------ private analysis ("Check a job")
def analyze_private(session: Session, user: User, text: str, title: str | None,
                    company: str | None) -> tuple[Posting, MatchResult]:
    """Store a pasted job as scope=private (owner only), extract, index for the owner's RAG, score.

    Logged as analyze.private: sizes, the new posting's id, the fit label, time. Never the text."""
    with timed("analyze.private", text_chars=len(text), title_given=bool(title), company_given=bool(company)) as log:
        posting, result = _analyze_private(session, user, text, title, company)
        log.update(posting_id=posting.id, fit_label=result.fit_label, eligibility=result.eligibility)
    return posting, result


def _analyze_private(session: Session, user: User, text: str, title: str | None,
                     company: str | None) -> tuple[Posting, MatchResult]:
    from ai.extract import extract_requirements
    from ai.rag import index_posting
    from ingest.normalize import content_hash, parse_location, parse_salary, parse_work_mode

    # Postgres text columns refuse NUL (0x00), and a paste or a PDF's extracted text can carry one.
    text, title, company = (v.replace("\x00", "") if v else v for v in (text, title, company))
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "Pasted job")[:120]
    title = title or first_line
    company = company or "Unknown company"
    chash = content_hash(title, company, text)
    city, province, country = parse_location(text[:500])
    smin, smax, currency, unit = parse_salary(text)
    reqs = extract_requirements(text, session=session)
    posting = Posting(scope="private", owner_user_id=user.id, source="private",
                      # A UUID, not the time in seconds: the same text pasted twice must get two rows.
                      source_id=f"u{user.id}:{uuid.uuid4().hex}", title=title,
                      company=company, location_text=None, city=city, province=province, country=country or "CA",
                      work_mode=parse_work_mode(text[:3000]), salary_min=smin, salary_max=smax,
                      salary_currency=currency, salary_unit=unit, description=text,
                      requirements=reqs.model_dump(), published_at=datetime.now(UTC), content_hash=chash,
                      status="active")
    session.add(posting)
    session.flush()
    index_posting(session, posting)
    context = [posting_view(p) for p in session.scalars(visible_postings(session, user)).all()]
    result = score_one(session, user, posting, context)
    profile = profile_view(session, user)
    session.add(Match(user_id=user.id, posting_id=posting.id, result=result.model_dump(mode="json"),
                      scorer_version=result.scorer_version, profile_hash=profile_hash(profile)))
    session.commit()
    return posting, result
