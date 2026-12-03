"""APScheduler job: daily ingest + Slack digest at INGEST_CRON. Off unless SCHEDULER_ENABLED=true."""

from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.config import get_settings

log = logging.getLogger("calibrada.scheduler")


def daily_job() -> None:
    from backend.app.db import session_scope
    from ingest.alerts.slack import send_daily_digests
    from ingest.pipeline import run_ingest

    with session_scope() as session:
        runs = run_ingest(session)
        log.info("scheduled ingest finished: %s", [(r.source, r.status, r.counts) for r in runs])
        send_daily_digests(session)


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
