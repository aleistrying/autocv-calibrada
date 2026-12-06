"""Rebuilding from a saved payload: same postings as the live fetch; a missing day is a failed run, not a miss."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from backend.app.models import Posting
from ingest.pipeline import run_source
from ingest.sources import archive
from ingest.sources.greenhouse import GreenhouseSource

FIX = Path(__file__).resolve().parents[1] / "fixtures"
DAY1 = datetime(2026, 12, 1, 12, tzinfo=UTC)


def test_replay_rebuilds_and_missing_day_is_not_a_miss(session, tmp_path):
    data = json.loads((FIX / "greenhouse_sample.json").read_text())
    live = GreenhouseSource("examplecorp", get_json=lambda url, params=None: data,
                            on_payload=archive.saver("greenhouse:examplecorp", DAY1.date(), tmp_path))
    assert run_source(session, live, DAY1).counts["new"] == 2

    saved = archive.payload_path("greenhouse:examplecorp", DAY1.date(), tmp_path)
    replay = GreenhouseSource("examplecorp", get_json=archive.replay_get_json(saved))
    again = run_source(session, replay, DAY1 + timedelta(days=1))
    assert again.status == "ok" and again.counts["unchanged"] == 2 and again.counts["new"] == 0

    missing = archive.payload_path("greenhouse:examplecorp", date(2026, 12, 9), tmp_path)
    gone_day = GreenhouseSource("examplecorp", get_json=archive.replay_get_json(missing))
    failed = run_source(session, gone_day, DAY1 + timedelta(days=8))
    assert failed.status == "failed" and "FileNotFoundError" in failed.error
    postings = session.scalars(select(Posting).where(Posting.source == "greenhouse")).all()
    assert [p.status for p in postings] == ["active", "active"] and all(p.misses == 0 for p in postings)
