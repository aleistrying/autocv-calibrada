"""Raw payload archive: every live fetch is saved, so the catalog can be rebuilt offline.

Layout (var/ is git-ignored):  var/raw/<YYYY-MM-DD>/<kind>_<token>.json.gz
Rebuild from a saved day:      python -m ingest.pipeline --replay 2026-12-06
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

from backend.app.config import REPO_ROOT

RAW_DIR = REPO_ROOT / "var" / "raw"


def payload_path(name: str, day: date, root: Path = RAW_DIR) -> Path:
    """Where the payload of source `name` ("greenhouse:faire") fetched on `day` lives."""
    kind, _, token = name.partition(":")
    return root / day.isoformat() / f"{kind}_{token}.json.gz"


def saver(name: str, day: date, root: Path = RAW_DIR) -> Callable[[object], None]:
    """A callback for an adapter's `on_payload`: writes the full JSON payload (one file per source per day)."""

    def save(data: object) -> None:
        path = payload_path(name, day, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(data, f)

    return save


def replay_get_json(path: Path) -> Callable:
    """A `get_json` stand-in that returns the saved payload instead of calling the network.

    A missing file raises FileNotFoundError, which the pipeline records as a failed run (never a miss).
    """

    def get_json(url: str, params: dict | None = None):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)

    return get_json
