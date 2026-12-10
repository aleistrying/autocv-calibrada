"""The admin Monitoring snapshot (GET /v1/admin/metrics): every number measured, none typed in.

Two kinds of source, and the page says which one each number has:
- this process (backend/app/metrics.py): requests, error rates, latency, guardrail hits, rejected uploads and
  embedding calls, counted from the structured log events since the last restart;
- the database: llm_calls (AI usage, cost from ai.llm.price_per_m), postings and ingest_runs (jobs data), matches
  and applications (matching quality, users only as "user #<id>"), eval_runs (the Lab's stored eval metrics).
The database part is cached for DB_CACHE_S so a page polling every 10 s never rescans the tables on each poll.
Aggregation runs in Python over plain column reads, so SQLite and Postgres give the same numbers.
"""

from __future__ import annotations

import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

import numpy as np
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ai.llm import price_per_m
from backend.app import metrics
from backend.app.config import get_settings
from backend.app.models import Application, EmbeddingCacheEntry, EvalRunRow, IngestRun, LLMCall, Match, Posting, User
from backend.app.schemas import (
    AIMetrics,
    CountItem,
    DayCount,
    EvalMetric,
    GuardrailMetrics,
    IngestRunSummary,
    JobsMetrics,
    LLMUsageRow,
    MatchingMetrics,
    MetricsOut,
    MinutePoint,
    RouteGroupStats,
    ServiceMetrics,
    SourceCount,
    UserMatchStats,
)
from ml.score import DEFAULT_THRESHOLDS, NO_SKILL_EVIDENCE_FIT_CAP

SERVICE_WINDOW_S = 15 * 60  # requests, error rate and latency: the last 15 minutes
AI_WINDOW_DAYS = 7  # llm_calls: the last 7 days
NEW_POSTINGS_DAYS = 14
RECENT_RUNS = 8
DB_CACHE_S = 30
# Application statuses that mean the user sent the application (models.Application.status).
APPLIED_STATUSES = {"applied", "interview", "offer", "rejected"}
# The stored eval numbers the page shows: (suite, variant or None for the suite's latest run, metric).
KEY_EVAL_METRICS = [
    ("matching", "feed_threshold", "strong_precision"),
    ("matching", "feed_threshold", "strong_recall"),
    ("matching", "feed_threshold", "shown_precision"),
    ("matching", "feed_threshold", "shown_recall"),
    ("matching", "gates", "false_exclusion_rate"),
    ("agent", None, "answer_accuracy"),
    ("agent", None, "tool_accuracy"),
    ("extraction", None, "must_skills_f1"),
    ("retrieval", None, "recall_at_5"),
]
TIMEOUT_WORDS = ("timeout", "timed out")

_cache_lock = threading.Lock()
_cache: dict = {}


def _pct(values: list[float], q: float) -> float:
    return round(float(np.percentile(values, q)), 1) if values else 0.0


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def _days(today: date, n: int) -> list[date]:
    return [today - timedelta(days=i) for i in range(n - 1, -1, -1)]


# ----------------------------------------------------------------------------------------------- this process
def service_metrics(session: Session, scheduler, now: float | None = None) -> ServiceMetrics:
    """Request numbers from metrics.py over the last SERVICE_WINDOW_S, plus a live DB ping and the scheduler."""
    now = time.time() if now is None else now
    started = metrics.started_at()
    window = min(SERVICE_WINDOW_S, max(now - started, 60.0))  # under a minute of uptime still counts as one minute
    samples = metrics.requests_since(now - SERVICE_WINDOW_S)
    n = len(samples)
    groups: dict[str, list] = defaultdict(list)
    for r in samples:
        groups[r.group].append(r)
    routes = [RouteGroupStats(group=g, requests=len(rs), errors_4xx=sum(400 <= r.status < 500 for r in rs),
                              errors_5xx=sum(r.status >= 500 for r in rs), p50_ms=_pct([r.ms for r in rs], 50),
                              p95_ms=_pct([r.ms for r in rs], 95))
              for g, rs in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
    minute0 = int(now // 60) * 60 - (SERVICE_WINDOW_S - 60)
    per_minute = []
    for m in range(minute0, int(now // 60) * 60 + 1, 60):
        rs = [r for r in samples if m <= r.at < m + 60]
        per_minute.append(MinutePoint(minute=datetime.fromtimestamp(m, UTC), requests=len(rs),
                                      errors=sum(r.status >= 400 for r in rs)))
    t0 = time.perf_counter()
    try:
        session.execute(text("SELECT 1"))
        db = session.get_bind().dialect.name
    except Exception as e:  # noqa: BLE001 - reported on the page, never raised
        db = f"error: {type(e).__name__}"
    db_ms = round((time.perf_counter() - t0) * 1000, 2)
    state, next_run = "disabled", None
    if scheduler is not None:
        state = "running" if getattr(scheduler, "running", False) else "stopped"
        job = scheduler.get_job("daily_ingest") if state == "running" else None
        next_run = getattr(job, "next_run_time", None)
    return ServiceMetrics(
        window_s=SERVICE_WINDOW_S, started_at=datetime.fromtimestamp(started, UTC), uptime_s=round(now - started, 1),
        requests=n, requests_per_min=round(n / (window / 60), 2),
        error_rate_4xx=_rate(sum(400 <= r.status < 500 for r in samples), n),
        error_rate_5xx=_rate(sum(r.status >= 500 for r in samples), n),
        p50_ms=_pct([r.ms for r in samples], 50), p95_ms=_pct([r.ms for r in samples], 95), routes=routes,
        per_minute=per_minute, health="ok" if not db.startswith("error") else "degraded", db=db, db_ms=db_ms,
        scheduler=state, scheduler_next_run=next_run, ingest_cron=get_settings().INGEST_CRON)


def _items(counts: dict[str, int]) -> list[CountItem]:
    return [CountItem(name=k, count=v) for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


# ----------------------------------------------------------------------------------------------- the database
def ai_metrics(session: Session, now: datetime) -> AIMetrics:
    """llm_calls of the last AI_WINDOW_DAYS: per provider/model/prompt, failures, timeouts, retries, cost."""
    since = now - timedelta(days=AI_WINDOW_DAYS)
    calls = session.scalars(select(LLMCall).where(LLMCall.created_at >= since)).all()
    groups: dict[tuple, list[LLMCall]] = defaultdict(list)
    for c in calls:
        groups[(c.provider, c.model, c.prompt_name, c.prompt_version)].append(c)
    rows, priced = [], False
    for (provider, model, name, version), cs in groups.items():
        p_in, p_out = price_per_m(provider, model)
        priced = priced or bool(p_in or p_out)
        tin, tout = sum(c.input_tokens or 0 for c in cs), sum(c.output_tokens or 0 for c in cs)
        rows.append(LLMUsageRow(provider=provider, model=model, prompt_name=name, prompt_version=version,
                                calls=len(cs), errors=sum(not c.ok for c in cs),
                                cache_hits=sum(c.cache_hit for c in cs),
                                input_tokens=tin, output_tokens=tout,
                                cost_usd=round((tin * p_in + tout * p_out) / 1_000_000, 6),
                                p95_ms=_pct([c.latency_ms for c in cs if not c.cache_hit], 95)))
    rows.sort(key=lambda r: (-r.calls, r.prompt_name))
    errors = [(c.error or "").lower() for c in calls if not c.ok]
    by_day: dict[date, list[LLMCall]] = defaultdict(list)
    for c in calls:
        by_day[c.created_at.astimezone(UTC).date()].append(c)
    embed = metrics.embedding_counts()
    return AIMetrics(
        window_days=AI_WINDOW_DAYS, calls=len(calls), provider_calls=sum(not c.cache_hit for c in calls),
        cache_hit_rate=_rate(sum(c.cache_hit for c in calls), len(calls)), failures=len(errors),
        timeouts=sum(any(w in e for w in TIMEOUT_WORDS) for e in errors),
        retries=sum(e.startswith("invalid_json") for e in errors),
        input_tokens=sum(r.input_tokens for r in rows), output_tokens=sum(r.output_tokens for r in rows),
        cost_usd=round(sum(r.cost_usd for r in rows), 6), priced=priced, rows=rows,
        per_day=[DayCount(day=d, count=len(by_day[d]), errors=sum(not c.ok for c in by_day[d]))
                 for d in _days(now.date(), AI_WINDOW_DAYS)],
        embed_provider=get_settings().EMBED_PROVIDER, embed_batches=embed.get("batches", 0),
        embed_texts=embed.get("requested", 0), embed_computed=embed.get("misses", 0),
        embed_cache_rows=session.scalar(select(func.count()).select_from(EmbeddingCacheEntry)) or 0,
        kill_switch=get_settings().LLM_KILL_SWITCH)


def guardrail_metrics(session: Session) -> GuardrailMetrics:
    """Hits since restart (metrics.py); sign-ups counted the way guardrails.check_signup counts them."""
    used = session.scalar(select(func.count()).select_from(User).where(User.auth_provider.in_(("guest", "password"))))
    return GuardrailMetrics(hits=_items(metrics.guardrail_hits()), rejected_uploads=_items(metrics.upload_rejections()),
                            signups_used=used or 0, signups_cap=get_settings().GUEST_SIGNUP_MAX_TOTAL)


def _has_must_have(requirements: dict | None) -> bool:
    return bool(requirements and [s for s in requirements.get("must_skills") or [] if str(s).strip()])


def jobs_metrics(session: Session, now: datetime) -> JobsMetrics:
    """Postings by status and source, new per day (first_seen), recent ingest runs, extraction coverage."""
    rows = session.execute(select(Posting.source, Posting.status, Posting.first_seen)).all()
    since = now.date() - timedelta(days=NEW_POSTINGS_DAYS - 1)
    new = Counter(fs.astimezone(UTC).date() for _, _, fs in rows if fs and fs.astimezone(UTC).date() >= since)
    by_source: dict[str, Counter] = defaultdict(Counter)
    for source, status, _ in rows:
        by_source[source]["total"] += 1
        by_source[source]["active"] += status == "active"
    reqs = session.scalars(select(Posting.requirements).where(Posting.status == "active")).all()
    active = len(reqs)
    runs = session.scalars(select(IngestRun).order_by(IngestRun.id.desc()).limit(RECENT_RUNS)).all()
    return JobsMetrics(
        total=len(rows), active=active, gone=sum(status == "gone" for _, status, _ in rows),
        new_per_day=[DayCount(day=d, count=new[d]) for d in _days(now.date(), NEW_POSTINGS_DAYS)],
        sources=[SourceCount(source=s, total=c["total"], active=c["active"])
                 for s, c in sorted(by_source.items(), key=lambda kv: -kv[1]["total"])],
        runs=[IngestRunSummary(id=r.id, source=r.source, status=r.status, started_at=r.started_at,
                               duration_s=round((r.finished_at - r.started_at).total_seconds(), 1)
                               if r.finished_at else None,
                               fetched=int((r.counts or {}).get("fetched", 0)), new=int((r.counts or {}).get("new", 0)),
                               errors=int((r.counts or {}).get("errors", 0)), error=(r.error or "")[:160] or None)
              for r in runs],
        with_requirements_rate=_rate(sum(r is not None for r in reqs), active),
        with_must_have_rate=_rate(sum(_has_must_have(r) for r in reqs), active),
        no_skill_fit_cap=NO_SKILL_EVIDENCE_FIT_CAP)



def _label(result: dict) -> str:
    """What the user sees on the card: Blocked when a gate failed, else the fit label (strong/possible/weak)."""
    return "blocked" if result.get("eligibility") == "FAIL" else str(result.get("fit_label") or "weak")


def matching_metrics(session: Session) -> MatchingMetrics:
    """Labels of the stored matches for active postings, per user and overall, plus the latest eval metrics."""
    kinds = dict(session.execute(select(User.id, User.auth_provider)).all())
    stats: dict[int, Counter] = defaultdict(Counter)
    results = session.execute(select(Match.user_id, Match.result).join(Posting, Posting.id == Match.posting_id)
                              .where(Posting.status == "active")).all()
    for user_id, result in results:
        c = stats[user_id]
        c["matches"] += 1
        c[_label(result or {})] += 1
        c["unknown"] += (result or {}).get("eligibility") == "UNKNOWN"
    for user_id, status in session.execute(select(Application.user_id, Application.status)).all():
        stats[user_id]["saved"] += 1
        stats[user_id]["applied"] += status in APPLIED_STATUSES

    def row(name: str, kind: str, c: Counter) -> UserMatchStats:
        return UserMatchStats(user=name, kind=kind, **{k: c[k] for k in ("matches", "strong", "possible", "weak",
                                                                          "blocked", "unknown", "saved", "applied")})

    users = [row(f"user #{uid}", kinds.get(uid, "?"), c) for uid, c in sorted(stats.items())]
    overall = sum(stats.values(), Counter())
    return MatchingMetrics(overall=row("all users", "all", overall), users=users, evals=latest_evals(session),
                           strong_threshold=DEFAULT_THRESHOLDS["strong"],
                           possible_threshold=DEFAULT_THRESHOLDS["possible"])


def latest_evals(session: Session) -> list[EvalMetric]:
    """The newest stored run (eval_runs, what the Lab charts) for each KEY_EVAL_METRICS entry that has one."""
    out = []
    for suite, variant, metric in KEY_EVAL_METRICS:
        stmt = select(EvalRunRow).where(EvalRunRow.suite == suite)
        if variant:
            stmt = stmt.where(EvalRunRow.variant == variant)
        runs = session.scalars(stmt.order_by(EvalRunRow.created_at.desc(), EvalRunRow.id.desc()).limit(20)).all()
        run = next((r for r in runs if metric in (r.metrics or {})), None)
        if run is not None:
            out.append(EvalMetric(suite=suite, variant=run.variant, metric=metric, value=float(run.metrics[metric]),
                                  n=run.n, created_at=run.created_at))
    return out


def _db_sections(session: Session, now: datetime) -> dict:
    with _cache_lock:
        hit = _cache.get("db")
        if hit and time.monotonic() - hit[0] < DB_CACHE_S:
            return hit[1]
    sections = {"db_measured_at": now, "ai": ai_metrics(session, now), "jobs": jobs_metrics(session, now),
                "matching": matching_metrics(session)}
    with _cache_lock:
        _cache["db"] = (time.monotonic(), sections)
    return sections


def clear_cache() -> None:
    """Forget the cached database sections (tests, and after a write the page should show at once)."""
    with _cache_lock:
        _cache.clear()


def snapshot(session: Session, scheduler=None) -> MetricsOut:
    """Everything the Monitoring page shows. Reads only; never calls a model or a remote service."""
    now = datetime.now(UTC)
    db = _db_sections(session, now)
    return MetricsOut(generated_at=now, service=service_metrics(session, scheduler),
                      guardrails=guardrail_metrics(session), **db)
