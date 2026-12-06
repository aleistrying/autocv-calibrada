"""Local postings file: read offline, fed to the normal pipeline, off unless configured, bad lines skipped."""

import json
from datetime import UTC, datetime

from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import Posting
from ingest.pipeline import load_sources, run_source
from ingest.sources.local_file import LocalFileSource

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)
TWO = [
    {"source": "local", "source_id": "acme:1", "url": "https://jobs.example.com/1", "title": "ML Intern",
     "company": "Acme Example", "location_text": "Toronto, ON (Hybrid)", "city": "Toronto", "province": "ON",
     "country": "CA", "work_mode": "hybrid", "salary_min": 30, "salary_max": 35, "salary_currency": "CAD",
     "salary_unit": "hour", "description": "Requirements:\n- Python\n- SQL", "posted_at": "2026-11-20",
     "deadline": None},
    {"source": "local", "source_id": "acme:2", "url": None, "title": "Data Analyst", "company": "Acme Example",
     "location_text": "Remote, Canada", "city": None, "province": None, "country": "CA", "work_mode": None,
     "salary_min": None, "salary_max": None, "salary_currency": None, "salary_unit": None,
     "description": "Requirements:\n- Excel", "posted_at": "2026-11-21T09:00:00", "deadline": "2026-12-31"},
]


def write(path, rows, extra=""):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n" + extra, encoding="utf-8")
    return path


def test_local_file_feeds_the_pipeline_and_is_idempotent(session, tmp_path):
    src = LocalFileSource(write(tmp_path / "mine.local.jsonl", TWO))
    first = run_source(session, src, NOW)
    assert first.status == "ok" and first.counts["new"] == 2
    rows = {p.source_id: p for p in session.scalars(select(Posting).where(Posting.source == "local"))}
    assert rows["acme:1"].work_mode == "hybrid" and rows["acme:1"].salary_unit == "hour"
    assert rows["acme:2"].deadline is not None and rows["acme:2"].published_at is not None
    assert rows["acme:2"].work_mode == "remote"  # null in the file -> parsed by the normalizer
    again = run_source(session, src, NOW)
    assert again.counts["new"] == 0 and again.counts["unchanged"] == 2


def test_bad_lines_are_skipped_and_counted(tmp_path):
    src = LocalFileSource(write(tmp_path / "mine.local.jsonl", TWO, extra='not json\n[1, 2]\n{"title": "x"}\n'))
    assert len(list(src.fetch())) == 2 and src.skipped == 3
    assert src.health() == {"source": "local", "ok": True, "path": "mine.local.jsonl", "skipped": 3}


def test_local_source_is_off_unless_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_POSTINGS_JSONL", "")
    get_settings.cache_clear()
    assert not any(s.name == "local" for s in load_sources(live=False))
    path = write(tmp_path / "mine.local.jsonl", TWO)
    monkeypatch.setenv("LOCAL_POSTINGS_JSONL", str(path))
    get_settings.cache_clear()
    try:
        local = [s for s in load_sources(live=False) if s.name == "local"]
        assert len(local) == 1 and local[0].path == path
    finally:
        monkeypatch.delenv("LOCAL_POSTINGS_JSONL")
        get_settings.cache_clear()


def test_gitignore_keeps_personal_postings_out():
    from backend.app.config import REPO_ROOT

    ignore = (REPO_ROOT / ".gitignore").read_text().splitlines()
    assert "autocv-local/" in ignore and "*.local.jsonl" in ignore
