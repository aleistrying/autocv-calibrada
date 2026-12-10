"""Lab and Monitoring operations: start an ingest run, list runs, LLM call statistics and the measured monitoring
snapshot. Admin-only (see auth.admin_user)."""

import threading
import time
from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth import admin_user
from backend.app.config import get_settings
from backend.app.db import get_session, session_scope
from backend.app.errors import AppError
from backend.app.models import IngestRun, LLMCall, User
from backend.app.observability import log_event, timed
from backend.app.schemas import DigestSendOut, IngestRunOut, IngestStartOut, LLMStatsOut, LLMStatsRow, MetricsOut
from backend.app.services import monitoring

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def _run_in_background(run_ids: list[int]) -> None:
    """Run each pre-created IngestRun, then rescore every user's matches and
    send the failure alert (Slack, if configured).

    Uses its own session (session_scope): it runs after the response was sent."""
    from backend.app.services.jobs import rescore_all
    from ingest.alerts.slack import send_failure_alert
    from ingest.pipeline import load_sources, run_source

    adapters = {a.name: a for a in load_sources()}
    with timed("ingest.background", run_ids=run_ids), session_scope() as session:
        for run_id in run_ids:
            run = session.get(IngestRun, run_id)
            adapter = adapters.get(run.source)
            if adapter is None:
                run.status, run.error, run.finished_at = "failed", "source no longer configured", datetime.now(UTC)
                continue
            run_source(session, adapter, run=run)
        rescore_all(session)
        session.commit()
        send_failure_alert([session.get(IngestRun, i) for i in run_ids])


@router.post("/ingest/run", response_model=IngestStartOut, status_code=202)
def start_ingest(background: BackgroundTasks, _: User = Depends(admin_user), session: Session = Depends(get_session)):
    """Starts one run per enabled source in ingest/sources.yaml (the fixture source works offline)."""
    from ingest.pipeline import load_sources

    runs = [IngestRun(source=a.name, status="running", counts={}) for a in load_sources()]
    session.add_all(runs)
    session.commit()
    ids = [r.id for r in runs]
    log_event("ingest.started", run_ids=ids, sources=[r.source for r in runs])
    background.add_task(_run_in_background, ids)
    return IngestStartOut(run_id=ids[0], run_ids=ids)


@router.get("/runs", response_model=list[IngestRunOut])
def runs(limit: int = 50, _: User = Depends(admin_user), session: Session = Depends(get_session)):
    return session.scalars(select(IngestRun).order_by(IngestRun.id.desc()).limit(min(limit, 500))).all()


DIGEST_COOLDOWN_S = 30
_digest_last: dict[int, float] = {}
_digest_lock = threading.Lock()


@router.post("/digest/send", response_model=DigestSendOut)
def send_my_digest(user: User = Depends(admin_user), session: Session = Depends(get_session)) -> DigestSendOut:
    """Demo trigger: builds and sends the Slack digest for the signed-in admin ONLY, with the scheduler's per-user
    logic. Same rule as the scheduler: only users in ADMIN_EMAILS (the webhook is one shared channel). Once per
    30 s per user. Never returns the webhook; `preview` is the plain text that was sent."""
    from ingest.alerts.slack import build_user_digest, send

    if not get_settings().is_admin_email(user.email):

        raise AppError(403, "forbidden", "The Slack digest goes only to users listed in ADMIN_EMAILS.")
    now = time.monotonic()
    with _digest_lock:
        wait = DIGEST_COOLDOWN_S - (now - _digest_last.get(user.id, -DIGEST_COOLDOWN_S))
        if wait > 0:
            raise AppError(429, "rate_limited", f"Digest just sent. Try again in {int(wait) + 1} s.")
        _digest_last[user.id] = now
    payload = build_user_digest(session, user)
    result = send(payload["text"], payload=payload)
    jobs = len(payload.get("attachments", []))
    log_event("slack.digest_manual", jobs=jobs, sent=bool(result.get("sent")))
    return DigestSendOut(sent=bool(result.get("sent")), jobs=jobs, preview=payload["text"])


def _pct(values: list[int], q: float) -> float:
    return float(np.percentile(values, q)) if values else 0.0


@router.get("/llm-stats", response_model=LLMStatsOut)
def llm_stats(_: User = Depends(admin_user), session: Session = Depends(get_session)) -> LLMStatsOut:
    """Calls, error rate, p50/p95 latency (cache hits excluded from latency) and tokens per purpose/prompt."""
    calls = session.scalars(select(LLMCall).order_by(LLMCall.id.desc()).limit(10_000)).all()
    groups: dict[tuple, list[LLMCall]] = defaultdict(list)
    for c in calls:
        groups[(c.purpose, c.prompt_name, c.prompt_version, c.provider, c.model)].append(c)
    rows = []
    for (purpose, name, version, provider, model), cs in sorted(groups.items()):
        lat = [c.latency_ms for c in cs if not c.cache_hit]
        rows.append(LLMStatsRow(purpose=purpose, prompt_name=name, prompt_version=version, provider=provider,
                                model=model, calls=len(cs), errors=sum(not c.ok for c in cs),
                                cache_hits=sum(c.cache_hit for c in cs), p50_ms=_pct(lat, 50), p95_ms=_pct(lat, 95),
                                input_tokens=sum(c.input_tokens or 0 for c in cs),
                                output_tokens=sum(c.output_tokens or 0 for c in cs)))
    lat_all = [c.latency_ms for c in calls if not c.cache_hit]
    n = len(calls)
    return LLMStatsOut(total_calls=n, error_rate=(sum(not c.ok for c in calls) / n) if n else 0.0,
                       cache_hit_rate=(sum(c.cache_hit for c in calls) / n) if n else 0.0,
                       p50_ms=_pct(lat_all, 50), p95_ms=_pct(lat_all, 95), rows=rows)


@router.get("/metrics", response_model=MetricsOut)
def metrics(request: Request, _: User = Depends(admin_user), session: Session = Depends(get_session)) -> MetricsOut:
    """The Monitoring page's data: service, AI usage, guardrails, jobs data and matching quality, each measured
    (services/monitoring.py says how). Users appear only as "user #<id>". Read-only."""
    return monitoring.snapshot(session, getattr(request.app.state, "scheduler", None))
