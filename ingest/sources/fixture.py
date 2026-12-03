"""Offline source: data/fixtures/postings.jsonl. Dates are rebased so the fixture's reference day is today."""

import json
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.app.config import REPO_ROOT
from ingest.contracts import RawPosting

FIXTURE_FILE = REPO_ROOT / "data" / "fixtures" / "postings.jsonl"
REFERENCE_DATE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class FixtureSource:
    """Reads the synthetic postings. `rebase_dates=False` keeps the original dates (used by evals)."""

    name = "fixture"

    def __init__(self, path: Path = FIXTURE_FILE, rebase_dates: bool = True, now: datetime | None = None):
        self.path = path
        self.rebase_dates = rebase_dates
        self.now = now

    def _shift(self) -> timedelta:
        if not self.rebase_dates:
            return timedelta(0)
        now = self.now or datetime.now(UTC)
        return timedelta(days=(now.date() - REFERENCE_DATE.date()).days)

    def fetch(self) -> Iterable[RawPosting]:
        shift = self._shift()
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                p = json.loads(line)
                published = datetime.fromisoformat(p["published_at"]) + shift
                deadline = datetime.fromisoformat(p["deadline"]) + shift if p.get("deadline") else None
                raw = {k: p[k] for k in ("description", "city", "province", "country", "work_mode", "salary_min",
                                         "salary_max", "salary_currency", "salary_unit", "status", "requirements",
                                         "profession")}
                raw["deadline"] = deadline
                yield RawPosting(source=self.name, source_id=p["source_id"], url=p.get("url"), title=p["title"],
                                 company=p["company"], location_text=p["location_text"],
                                 description_html=p.get("description_html"), published_at=published, raw=raw)

    def health(self) -> dict:
        return {"source": self.name, "ok": self.path.exists(), "path": str(self.path.name)}
