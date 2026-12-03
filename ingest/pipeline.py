"""Ingest pipeline: fetch -> normalize -> dedupe -> extract requirements (cached by content hash)
-> chunk + embed -> lifecycle -> rescore users.

    python -m ingest.pipeline                       # all enabled sources in ingest/sources.yaml
    python -m ingest.pipeline --check greenhouse:faire
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import REPO_ROOT
from backend.app.models import IngestRun, Posting
from ingest.contracts import IngestCounts, SourceAdapter
from ingest.dedupe import upsert_posting
from ingest.lifecycle import apply_misses
from ingest.normalize import normalize
from ingest.sources.fixture import FixtureSource
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource

log = logging.getLogger("calibrada.ingest")
SOURCES_YAML = REPO_ROOT / "ingest" / "sources.yaml"


def load_sources(path: Path = SOURCES_YAML) -> list[SourceAdapter]:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    sources: list[SourceAdapter] = []
    if (cfg.get("fixture") or {}).get("enabled", True):
        sources.append(FixtureSource())
    gh = cfg.get("greenhouse") or {}
    if gh.get("enabled"):
        sources += [GreenhouseSource(b["token"], b.get("company")) for b in gh.get("boards", [])]
    lv = cfg.get("lever") or {}
    if lv.get("enabled"):
        sources += [LeverSource(c["company"], c.get("display_name")) for c in lv.get("companies", [])]
    return sources


def _prefix(adapter) -> tuple[str, str]:
    """(posting.source, source_id prefix) owned by this adapter, for the lifecycle step."""
    if adapter.name.startswith("greenhouse:"):
        return "greenhouse", adapter.token + ":"
    if adapter.name.startswith("lever:"):
        return "lever", adapter.company + ":"
    return adapter.name, ""


def ensure_requirements(session: Session, posting: Posting) -> None:
    """Fill posting.requirements: reuse any posting with the same content hash, else ask the LLM."""
    if posting.requirements:
        return
    cached = session.scalar(select(Posting.requirements).where(Posting.content_hash == posting.content_hash,
                                                               Posting.requirements.is_not(None)).limit(1))
    if cached:
        posting.requirements = cached
        return
    from ai.extract import extract_requirements

    posting.requirements = extract_requirements(posting.description, session=session).model_dump()


def run_source(session: Session, adapter: SourceAdapter, now: datetime | None = None,
               run: IngestRun | None = None) -> IngestRun:
    """Ingest one source. A failed fetch marks the run failed and never counts as a miss."""
    from ai.rag import index_posting

    now = now or datetime.now(UTC)
    run = run or IngestRun(source=adapter.name, status="running", started_at=now)
    session.add(run)
    session.flush()
    counts = IngestCounts()
    try:
        raws = list(adapter.fetch())
    except Exception as e:  # noqa: BLE001 - any fetch error = failed run, no lifecycle
        run.status, run.error, run.finished_at = "failed", f"{type(e).__name__}: {e}"[:500], datetime.now(UTC)
        run.counts = counts.model_dump()
        session.commit()
        log.warning("ingest %s failed: %s", adapter.name, e)
        return run
    counts.fetched = len(raws)
    counts.skipped_non_canada = getattr(adapter, "skipped_non_canada", 0)
    seen: set[str] = set()
    for raw in raws:
        seen.add(raw.source_id)
        try:
            with session.begin_nested():
                posting, action = upsert_posting(session, normalize(raw), now)
                field = "duplicates" if action == "duplicate" else action
                setattr(counts, field, getattr(counts, field) + 1)
                if action in ("new", "updated"):
                    ensure_requirements(session, posting)
                    index_posting(session, posting)
        except Exception as e:  # noqa: BLE001 - one bad posting must not stop the run
            counts.errors += 1
            log.warning("posting %s failed: %s", raw.source_id, e)
    source, prefix = _prefix(adapter)
    counts.gone = apply_misses(session, source, prefix, seen, now)
    run.status, run.finished_at, run.counts = "ok", datetime.now(UTC), counts.model_dump()
    session.commit()
    return run


def run_ingest(session: Session, sources: list[SourceAdapter] | None = None, now: datetime | None = None,
               rescore: bool = True) -> list[IngestRun]:
    """Run every source, then rescore all users so feeds reflect the new catalog."""
    runs = [run_source(session, a, now) for a in (sources if sources is not None else load_sources())]
    if rescore:
        from backend.app.services.jobs import rescore_all

        rescore_all(session)
        session.commit()
    return runs


def check(spec: str) -> dict:
    kind, _, token = spec.partition(":")
    adapter = GreenhouseSource(token) if kind == "greenhouse" else LeverSource(token)
    health = adapter.health()
    if health.get("ok"):
        jobs = list(adapter.fetch())
        health["canadian_jobs"] = len(jobs)
        health["skipped_non_canada"] = adapter.skipped_non_canada
    return health


def main() -> None:
    from backend.app.db import session_scope

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", help="greenhouse:<token> or lever:<company>; prints health, writes nothing")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.check:
        print(json.dumps(check(args.check), indent=2))
        return
    with session_scope() as session:
        for run in run_ingest(session):
            print(f"{run.source}: {run.status} {run.counts} {run.error or ''}")


if __name__ == "__main__":
    main()
