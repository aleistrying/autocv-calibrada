"""Insert or update one normalized posting; detect duplicates and reposts by content hash."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Posting
from ingest.contracts import NormalizedPosting

FIELDS = ["url", "title", "company", "location_text", "city", "province", "country", "work_mode", "salary_min",
          "salary_max", "salary_currency", "salary_unit", "description", "published_at", "deadline"]


def upsert_posting(session: Session, np: NormalizedPosting, now: datetime) -> tuple[Posting, str]:
    """Return (posting, action) where action is new | updated | unchanged | duplicate.

    - same (source, source_id): update in place; a changed content hash clears requirements for re-extraction.
    - same content hash as another ACTIVE public posting: duplicate, not inserted.
    - same content hash as a GONE posting: a repost; inserted with quality.repost_of = old id.
    """
    existing = session.scalar(select(Posting).where(Posting.source == np.source,
                                                    Posting.source_id == np.source_id))
    if existing is not None:
        existing.last_seen, existing.misses = now, 0
        if np.status == "active":
            existing.status = "active"
        if existing.content_hash == np.content_hash:
            return existing, "unchanged"
        for f in FIELDS:
            setattr(existing, f, getattr(np, f))
        existing.content_hash = np.content_hash
        existing.requirements = np.requirements.model_dump() if np.requirements else None
        return existing, "updated"

    twins = session.scalars(select(Posting).where(Posting.content_hash == np.content_hash,
                                                  Posting.scope == "public")).all()
    active_twin = next((t for t in twins if t.status == "active"), None)
    if active_twin is not None:
        return active_twin, "duplicate"
    quality: dict = {}
    requirements = np.requirements.model_dump() if np.requirements else None
    if twins:
        quality["repost_of"] = twins[0].id
        requirements = requirements or twins[0].requirements
    posting = Posting(scope="public", source=np.source, source_id=np.source_id, content_hash=np.content_hash,
                      status=np.status, first_seen=now, last_seen=now, misses=0, quality=quality or None,
                      requirements=requirements, **{f: getattr(np, f) for f in FIELDS})
    session.add(posting)
    session.flush()
    return posting, "new"
