"""APScheduler job: daily ingest + failure alert + Slack digest at INGEST_CRON. Off unless SCHEDULER_ENABLED=true."""

from __future__ import annotations

from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.config import get_settings
from backend.app.observability import log_context, log_event, timed


def run_daily(session, sources=None, now: datetime | None = None) -> dict:
    """Ingest every source, rescore, alert on failed sources, then send digests of the new matches.

    Safe to run twice: ingest upserts by (source, source_id), and the digest only lists postings first seen
    in this run, so a second run adds no postings and repeats no jobs.
    """
    from ingest.alerts.slack import send_daily_digests, send_failure_alert
    from ingest.pipeline import run_ingest

    started = now or datetime.now(UTC)
    with timed("scheduler.daily_ingest") as log:
        runs = run_ingest(session, sources, now)
        log.update(sources_count=len(runs), failed_sources=[r.source for r in runs if r.status == "failed"])
        out = {"runs": runs, "alert": send_failure_alert(runs), "digests": send_daily_digests(session, since=started)}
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
