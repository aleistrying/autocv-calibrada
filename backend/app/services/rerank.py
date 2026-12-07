"""AI re-rank for the feed (beta, opt-in): cache, server switch, usage limits. The judging is in ai/rerank.py.

`apply(session, user, prefs, rows, weak)` takes the feed's shown jobs in rules order and returns them re-ordered,
with the AI line for each judged job. It is only called for the "fit" sort. With RERANK_SCOPE="visible" (the default)
it only re-orders: the list of jobs, their labels and their gates come in and go out unchanged. With "wide"
(experimental) it also judges on-target rule-"weak" jobs (`wide_extras`) and shows those the judge scores
RERANK_WIDE_MIN_SCORE or more, still labelled weak; FAIL jobs are never passed in.

When the AI order is not used (user chose rules, server switch off) or only partly (usage limit reached, a
judgment failed), the jobs keep their rules positions and `note` says why in one line.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai import rerank as judge_mod
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import Posting, Preferences, RerankCache, User
from backend.app.observability import in_context, log_event
from backend.app.ratelimit import check_llm_quota
from backend.app.schemas import AiRerankOut

SWITCH_OFF = "AI re-rank is turned off on this server, so your matches are in the rules order."
LIMIT_REACHED = "AI usage limit reached: new jobs keep the rules order until it resets."


@dataclass
class Reranked:
    rows: list  # (Posting, MatchResult) in the order to show
    ai: dict[int, AiRerankOut] = field(default_factory=dict)  # posting id -> the AI line
    mode: str = "rules"  # the order actually used
    note: str | None = None
    extra_shown: int = 0  # wide scope: rule-"weak" jobs the judge brought into the list


def wide_extras(profile, weak: list, room: int, min_direction: float) -> list:
    """Wide scope: up to `room` rule-"weak" rows (not FAIL) whose direction fit (target title + level) is at least
    `min_direction`, best direction first, then best fit. Empty without target titles."""
    from backend.app.services.jobs import posting_view
    from ml.direction import direction_fit

    if room <= 0 or not profile.target_titles:
        return []
    scored = []
    for p, r in weak:
        if r.eligibility == "FAIL":  # include_blocked=true puts FAIL rows in the feed; they are never extras
            continue
        found = direction_fit(profile, posting_view(p))
        if found is not None and found[0] >= min_direction:
            scored.append((found[0], r.fit, p, r))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [(p, r) for _, _, p, r in scored[:room]]


def apply(session: Session, user: User, prefs: Preferences, rows: list, weak: list | None = None) -> Reranked:
    """Re-order the first RERANK_TOP_N of `rows` (feed rows in rules order) by the AI judge's scores.

    `weak` (rule-"weak" rows, never FAIL) is used only with RERANK_SCOPE="wide"."""
    if (prefs.rank_mode or "rules") != "ai" or not (rows or weak):
        return Reranked(rows)
    s = get_settings()
    if not s.LLM_RERANK_ENABLED:
        return Reranked(rows, note=SWITCH_OFF)
    from backend.app.services.jobs import profile_view  # jobs.py imports this module

    head, tail = rows[:max(1, s.RERANK_TOP_N)], rows[max(1, s.RERANK_TOP_N):]
    profile = profile_view(session, user)
    extras = (wide_extras(profile, weak or [], s.RERANK_WIDE_CAP - len(head), s.RERANK_WIDE_MIN_DIRECTION)
              if s.RERANK_SCOPE == "wide" else [])
    head = head + extras
    summary = judge_mod.profile_summary(profile)
    phash = judge_mod.summary_hash(summary)
    provider = get_provider()
    version = load_prompt(judge_mod.PROMPT_NAME).version
    cached = {c.content_hash: c for c in session.scalars(select(RerankCache).where(
        RerankCache.user_id == user.id, RerankCache.profile_hash == phash,
        RerankCache.prompt_version == version, RerankCache.model == provider.model,
        RerankCache.content_hash.in_([p.content_hash for p, _ in head])))}
    todo = [p for p, _ in head if p.content_hash not in cached]
    cache_hits = len(head) - len(todo)
    note = None
    if todo:
        try:
            check_llm_quota(user)  # one feed load with new judgments = one AI request (LLM_RATE_LIMIT_*)
        except AppError:
            todo, note = [], LIMIT_REACHED
    judged = _judge_and_store(session, user, todo, summary, phash, version, provider) if todo else {}
    cached |= judged
    # Counts only: which jobs, the scores and the reasons stay in rerank_cache.
    log_event("rerank.apply", scope=s.RERANK_SCOPE, head_count=len(head), extras_count=len(extras),
              cache_hits=cache_hits, judged_count=len(judged),
              failed_count=sum(1 for c in judged.values() if c.score is None),
              limit_reached=note == LIMIT_REACHED, prompt_version=version, model=provider.model)

    scores, ai = {}, {}
    for p, _ in head:
        c = cached.get(p.content_hash)
        if c is not None and c.score is not None:
            scores[p.id] = c.score
            ai[p.id] = AiRerankOut(score=c.score, reason=c.reason or "", quote=c.quote or "")
    # Wide scope: a weak job joins the list only with a judgment of RERANK_WIDE_MIN_SCORE or more.
    extra_ids = {p.id for p, _ in extras}
    keep = [(p, r) for p, r in head if p.id not in extra_ids or (scores.get(p.id) or 0) >= s.RERANK_WIDE_MIN_SCORE]
    if not scores:
        return Reranked(rows, note=note)
    by_id = {p.id: (p, r) for p, r in keep}
    order = judge_mod.ai_order([p.id for p, _ in keep], scores)
    return Reranked([by_id[i] for i in order] + tail, ai=ai, mode="ai", note=note,
                    extra_shown=sum(1 for i in order if i in extra_ids))


def _judge_and_store(session: Session, user: User, postings: list[Posting], summary: str, phash: str,
                     version: str, provider) -> dict[str, RerankCache]:
    """Judge each posting (parallel on a real provider) and cache every answer, failures included: a failed
    judgment keeps the rules position until the profile, the posting, the prompt or the model changes."""
    from backend.app.services.jobs import posting_view

    views = [posting_view(p) for p in postings]
    workers = 1 if provider.name == "fake" else max(1, min(get_settings().RERANK_WORKERS, len(views)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # in_context: the judge's llm.call lines carry this request's trace id.
        verdicts = list(pool.map(in_context(lambda v: judge_mod.judge(summary, v, provider=provider)), views))
    out: dict[str, RerankCache] = {}
    for p, v in zip(postings, verdicts, strict=True):
        if p.content_hash in out:  # two postings with the same text: one judgment
            continue
        row = RerankCache(user_id=user.id, profile_hash=phash, content_hash=p.content_hash,
                          prompt_version=version, model=provider.model,
                          score=v.score if v else None, reason=v.reason[:300] if v else None,
                          quote=v.quote[:300] if v else None)
        try:
            with session.begin_nested():  # a parallel request may have stored the same key first
                session.add(row)
        except IntegrityError:
            continue
        out[p.content_hash] = row
    session.commit()
    return out
