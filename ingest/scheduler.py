"""APScheduler job: daily per-user ingest + failure alert + Slack digest at INGEST_CRON. Off unless
SCHEDULER_ENABLED=true."""

from __future__ import annotations

from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.config import get_settings
from backend.app.observability import log_context, log_event, timed


def run_daily(session, sources=None, now: datetime | None = None) -> dict:
    """Ingest every source for every user's queries, rescore, alert on failed sources, then send digests.

    The queries (ingest/queries.py) come from all users' target titles and accepted suggested roles; with
    INGEST_QUERY_FILTER only postings matching one are stored. `out["queries"]` has the counts and, per user, how
    many new postings matched their queries.

    Safe to run twice: ingest upserts by (source, source_id), and the digest only lists postings first seen
    in this run, so a second run adds no postings and repeats no jobs.
    """
    from ingest.alerts.slack import send_daily_digests, send_failure_alert
    from ingest.pipeline import run_ingest
    from ingest.queries import new_per_user, plan_for

    s = get_settings()
    started = now or datetime.now(UTC)
    with timed("scheduler.daily_ingest") as log:
        plan = plan_for(session, s.INGEST_MAX_QUERIES_PER_RUN) if s.INGEST_USER_QUERIES else None
        keep = plan.matches if plan and plan.queries and s.INGEST_QUERY_FILTER else None
        runs = run_ingest(session, sources, now, keep=keep)
        log.update(sources_count=len(runs), failed_sources=[r.source for r in runs if r.status == "failed"])
        queries = {**plan.summary(), "new_per_user": new_per_user(session, plan, started)} if plan else None
        if queries:
            log.update(queries_count=queries["queries_count"], queries_dropped=queries["queries_dropped"],
                       users_with_new=sum(1 for n in queries["new_per_user"].values() if n))
        out = {"runs": runs, "alert": send_failure_alert(runs), "digests": send_daily_digests(session, since=started),
               "queries": queries}
        log["digests_count"] = len(out["digests"])
    return out


def daily_job() -> None:
    """The scheduled job: one run_daily in its own session, under its own trace id (job=daily_ingest)."""
    from backend.app.db import session_scope

    with log_context(job="daily_ingest"), session_scope() as session:
        run_daily(session)


def start_scheduler() -> BackgroundScheduler | None:
    """Start the background cron (UTC) for `daily_job`, or return None when SCHEDULER_ENABLED is off.
    max_instances=1 and coalesce=True: a slow run is never overlapped and missed ticks collapse into one."""
    s = get_settings()
    if not s.SCHEDULER_ENABLED:
        return None
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(daily_job, CronTrigger.from_crontab(s.INGEST_CRON, timezone="UTC"), id="daily_ingest",
                      max_instances=1, coalesce=True)
    scheduler.start()
    log_event("scheduler.start", cron=s.INGEST_CRON)
    return scheduler
