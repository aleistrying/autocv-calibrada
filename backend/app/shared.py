"""Small standard-library helpers that several packages need (ml, ai, ingest, evals, services).

Rule: a helper lives here only when it has no app dependency (no settings, no database, no model, no network)
and at least two packages use it. Domain helpers stay in their own module; docs/ARCHITECTURE.md
"Where shared code lives" says which one.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path


def read_jsonl(path: Path | str) -> list[dict]:
    """Every non-blank line of a UTF-8 JSON Lines file, parsed. A bad line raises (fixtures must be valid)."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def as_utc(dt: datetime) -> datetime:
    """A naive datetime read as UTC (SQLite drops the timezone); an aware one is returned unchanged."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
