"""Local source: your own postings from a JSONL file outside the repo, for testing with real jobs.

The path comes from LOCAL_POSTINGS_JSONL. Each line is one posting in the same shape as
data/fixtures/postings.jsonl (source_id, url, title, company, location_text, city, province, country,
work_mode, salary_min/max/currency/unit, description, posted_at or published_at, deadline).
Missing or null fields are left for the normalizer to parse, exactly as for a live board.
No network: the file is read and fed to the normal normalize/dedupe/lifecycle pipeline.
"""

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from ingest.contracts import RawPosting

# Fields copied into RawPosting.raw only when present, so a null never overrides what the normalizer parses.
PASSTHROUGH = ("description", "city", "province", "country", "work_mode", "salary_min", "salary_max",
               "salary_currency", "salary_unit")


def _date(value) -> datetime | None:
    """ISO date or datetime string -> aware datetime (UTC when no zone is given); anything else -> None."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class LocalFileSource:
    """Reads postings from a local JSONL file. Lines that are not valid JSON objects are skipped and counted."""

    name = "local"

    def __init__(self, path: Path):
        self.path = Path(path).expanduser()
        self.skipped = 0

    def fetch(self) -> Iterable[RawPosting]:
        self.skipped = 0
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    p = json.loads(line)
                    if not isinstance(p, dict):
                        raise ValueError("not an object")
                    raw = {k: p[k] for k in PASSTHROUGH if p.get(k) not in (None, "")}
                    raw["deadline"] = _date(p.get("deadline"))
                    yield RawPosting(source=self.name, source_id=str(p["source_id"]), url=p.get("url"),
                                     title=p["title"], company=p["company"], location_text=p.get("location_text"),
                                     published_at=_date(p.get("published_at") or p.get("posted_at")), raw=raw)
                except (ValueError, KeyError, TypeError):
                    self.skipped += 1

    def health(self) -> dict:
        # File name only: the full path can name a person's home folder.
        return {"source": self.name, "ok": self.path.is_file(), "path": self.path.name, "skipped": self.skipped}
