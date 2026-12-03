"""Posting lifecycle: missing from SUCCESSFUL fetches on 2 different days -> "gone". Failed fetches never count."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Posting
from ingest.contracts import MISSES_BEFORE_GONE


def apply_misses(session: Session, source: str, source_id_prefix: str, seen_source_ids: set[str],
                 now: datetime) -> int:
    """Call only after a successful fetch. Returns how many postings became gone in this run."""
    today = now.date().isoformat()
    gone = 0
    stmt = select(Posting).where(Posting.source == source, Posting.scope == "public", Posting.status == "active",
                                 Posting.source_id.startswith(source_id_prefix))
    for posting in session.scalars(stmt):
        if posting.source_id in seen_source_ids:
            continue
        quality = dict(posting.quality or {})
        if quality.get("last_miss_date") == today:
            continue  # at most one miss per day
        quality["last_miss_date"] = today
        posting.quality = quality
        posting.misses += 1
        if posting.misses >= MISSES_BEFORE_GONE:
            posting.status = "gone"
            gone += 1
    return gone
