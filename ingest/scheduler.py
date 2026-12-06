"""APScheduler job: daily ingest + failure alert + Slack digest at INGEST_CRON. Off unless SCHEDULER_ENABLED=true."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.config import get_settings

log = logging.getLogger("calibrada.scheduler")


def run_daily(session, sources=None, now: datetime | None = None) -> dict:
    """Ingest every source, rescore, alert on failed sources, then send digests of the new matches.

    Safe to run twice: ingest upserts by (source, source_id), and the digest only lists postings first seen
    in this run, so a second run adds no postings and repeats no jobs.
    """
    from ingest.alerts.slack import send_daily_digests, send_failure_alert
    from ingest.pipeline import run_ingest

    started = now or datetime.now(UTC)
    runs = run_ingest(session, sources, now)
    log.info("daily ingest finished: %s", [(r.source, r.status, r.counts) for r in runs])
    return {"runs": runs, "alert": send_failure_alert(runs), "digests": send_daily_digests(session, since=started)}


def daily_job() -> None:
    """The scheduled job: one run_daily in its own session."""
    from backend.app.db import session_scope

    with session_scope() as session:
        run_daily(session)


def start_scheduler() -> BackgroundScheduler | None:
    s = get_settings()
    if not s.SCHEDULER_ENABLED:
        return None
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(daily_job, CronTrigger.from_crontab(s.INGEST_CRON, timezone="UTC"), id="daily_ingest",
                      max_instances=1, coalesce=True)
    scheduler.start()
    log.info("scheduler started with cron %r", s.INGEST_CRON)
    return scheduler
