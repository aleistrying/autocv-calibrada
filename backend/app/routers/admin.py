from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.config import get_settings
from backend.app.db import get_session, session_scope
from backend.app.errors import AppError
from backend.app.models import IngestRun, LLMCall, User
from backend.app.observability import log_event, timed
from backend.app.schemas import IngestRunOut, IngestStartOut, LLMStatsOut, LLMStatsRow

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def _admin_emails() -> set[str]:
    return {e.strip().lower() for e in get_settings().ADMIN_EMAILS.split(",") if e.strip()}


def admin_user(user: User = Depends(current_user)) -> User:
    """Who may use the Lab endpoints (/v1/admin/*, /v1/evals/*).

    DEV_MODE on: every signed-in user, or only ADMIN_EMAILS when that list is set (403 for the rest).
    DEV_MODE off: only ADMIN_EMAILS (so an operator can still start an ingest); everyone else gets a 404,
    as if the Lab did not exist, because for users it does not.
    """
    allowed = _admin_emails()
    is_admin = user.email.lower() in allowed
    if not get_settings().DEV_MODE and not is_admin:
        raise AppError(404, "not_found", "Not found.")
    if allowed and not is_admin:
        raise AppError(403, "forbidden", "Admins only.")
    return user


def _run_in_background(run_ids: list[int]) -> None:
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
