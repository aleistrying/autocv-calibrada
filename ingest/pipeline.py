"""Ingest pipeline: fetch -> normalize -> dedupe -> extract requirements (cached by content hash)
-> chunk + embed -> lifecycle -> rescore users.

    python -m ingest.pipeline                       # all enabled sources in ingest/sources.yaml
    python -m ingest.pipeline --check greenhouse:faire
    python -m ingest.pipeline --replay 2026-12-06   # rebuild from saved payloads, no network
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, date, datetime, time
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
from ingest.sources import archive
from ingest.sources.fixture import FixtureSource
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource
from ingest.sources.local_file import LocalFileSource

log = logging.getLogger("calibrada.ingest")
SOURCES_YAML = REPO_ROOT / "ingest" / "sources.yaml"


def load_sources(path: Path = SOURCES_YAML, live: bool | None = None, replay_day: date | None = None,
                 raw_dir: Path = archive.RAW_DIR) -> list[SourceAdapter]:
    """Build the enabled adapters.

    Public boards are used only when `live` (default: the INGEST_LIVE setting) or `replay_day` is set, so
    tests and CI never touch the network. Live fetches save their payload under `raw_dir`; with
    `replay_day` the adapters read that day's saved payloads instead of the network.
    """
    from backend.app.config import get_settings

    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    boards_on = bool(replay_day) or (get_settings().INGEST_LIVE if live is None else live)
    today = datetime.now(UTC).date()

    def io(name: str) -> dict:
        if replay_day:
            return {"get_json": archive.replay_get_json(archive.payload_path(name, replay_day, raw_dir))}
        return {"on_payload": archive.saver(name, today, raw_dir)}

    sources: list[SourceAdapter] = []
    if (cfg.get("fixture") or {}).get("enabled", True):
        sources.append(FixtureSource())
    gh = cfg.get("greenhouse") or {}
    if boards_on and gh.get("enabled"):
        sources += [GreenhouseSource(b["token"], b.get("company"), **io(f"greenhouse:{b['token']}"))
                    for b in gh.get("boards", [])]
    lv = cfg.get("lever") or {}
    if boards_on and lv.get("enabled"):
        sources += [LeverSource(c["company"], c.get("display_name"), **io(f"lever:{c['company']}"))
                    for c in lv.get("companies", [])]
    # Local file: on when sources.yaml enables it with a path, or when LOCAL_POSTINGS_JSONL is set (the override).
    local = cfg.get("local_file") or {}
    local_path = get_settings().LOCAL_POSTINGS_JSONL or (local.get("path") if local.get("enabled") else "")
    if local_path:
        sources.append(LocalFileSource(Path(local_path)))
    return sources


def _prefix(adapter) -> tuple[str, str]:
    """(posting.source, source_id prefix) owned by this adapter, for the lifecycle step."""
    if adapter.name.startswith("greenhouse:"):
        return "greenhouse", adapter.token + ":"
    if adapter.name.startswith("lever:"):
        return "lever", adapter.company + ":"
    return adapter.name, ""


def ensure_requirements(session: Session, posting: Posting) -> None:
    """Fill posting.requirements: reuse any posting with the same content hash, else ask the LLM.

    The lookup skips the posting itself and empty values: a cleared JSON column holds a JSON null, which
    `IS NOT NULL` does not filter out, so taking the first row could pick an empty one and extract again.
    """
    if posting.requirements:
        return
    same_content = session.scalars(select(Posting.requirements).where(Posting.content_hash == posting.content_hash,
                                                                      Posting.id != posting.id)).all()
    cached = next((r for r in same_content if r), None)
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
    ap.add_argument("--live", action="store_true", help="fetch the public boards even if INGEST_LIVE=false")
    ap.add_argument("--replay", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="rebuild from the payloads saved under var/raw/<day>/ instead of fetching")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.check:
        print(json.dumps(check(args.check), indent=2))
        return
    sources = load_sources(live=True if args.live else None, replay_day=args.replay)
    # A replay acts as if it ran that day, so the two-miss rule counts days the same way.
    now = datetime.combine(args.replay, time(12), tzinfo=UTC) if args.replay else None
    with session_scope() as session:
        for run in run_ingest(session, sources, now):
            print(f"{run.source}: {run.status} {run.counts} {run.error or ''}")


if __name__ == "__main__":
    main()
