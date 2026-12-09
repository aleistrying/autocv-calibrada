"""Ingest pipeline: fetch -> normalize -> dedupe -> extract requirements (cached by content hash)
-> chunk + embed -> lifecycle -> rescore users.

A posting whose extraction hits a timeout or another transient error (connection error, HTTP 429/5xx) is retried
once at the end of the same run, with LLM_RETRY_TIMEOUT_S when it is set; permanent errors (invalid JSON after
the provider's own retry, validation errors, bad data) are never retried. Counts: retried, recovered,
retry_failed; errors = postings not stored.

    python -m ingest.pipeline                       # all enabled sources in ingest/sources.yaml
    python -m ingest.pipeline --check greenhouse:faire   # also lever:, ashby:, smartrecruiters:
    python -m ingest.pipeline --replay 2026-12-06   # rebuild from saved payloads, no network
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from pathlib import Path
from time import monotonic

import httpx
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import REPO_ROOT
from backend.app.models import IngestRun, Posting
from backend.app.observability import configure, log_event, log_exception
from ingest.contracts import IngestCounts, RawPosting, SourceAdapter
from ingest.dedupe import upsert_posting
from ingest.lifecycle import apply_misses
from ingest.normalize import normalize
from ingest.sources import archive
from ingest.sources.ashby import AshbySource
from ingest.sources.fixture import FixtureSource
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource
from ingest.sources.local_file import LocalFileSource
from ingest.sources.smartrecruiters import SmartRecruitersSource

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
    if boards_on:
        sources += board_adapters(cfg, io)
        # The wider Canadian board list joins the daily catalog only when sources.yaml turns it on: every new
        # posting it brings is sent to the LLM for extraction, which costs money.
        extra = cfg.get("canada_boards") or {}
        if extra.get("enabled") and extra.get("path"):
            names = {s.name for s in sources}
            more = yaml.safe_load((REPO_ROOT / extra["path"]).read_text(encoding="utf-8")) or {}
            sources += [a for a in board_adapters(more, io) if a.name not in names]
    # Local file: on when sources.yaml enables it with a path, or when LOCAL_POSTINGS_JSONL is set (the override).
    local = cfg.get("local_file") or {}
    local_path = get_settings().LOCAL_POSTINGS_JSONL or (local.get("path") if local.get("enabled") else "")
    if local_path:
        sources.append(LocalFileSource(Path(local_path)))
    return sources


def board_adapters(cfg: dict, io: Callable[[str], dict]) -> list[SourceAdapter]:
    """Greenhouse, Lever, Ashby and SmartRecruiters adapters from a board config.

    Two shapes are read: sources.yaml's `{enabled: true, boards: [...]}` (lever: `companies`), used only when
    enabled, and a plain list per platform as in canada_boards.yaml and diverse_boards.yaml. `io(name)` gives the
    adapter's get_json / on_payload (live and archived, or replayed).
    """
    def entries(kind: str, key: str) -> list[dict]:
        sec = cfg.get(kind) or []
        if isinstance(sec, list):
            return sec
        return sec.get(key, []) if sec.get("enabled") else []

    out: list[SourceAdapter] = []
    out += [GreenhouseSource(b["token"], b.get("company"), **io(f"greenhouse:{b['token']}"))
            for b in entries("greenhouse", "boards")]
    out += [LeverSource(c["company"], c.get("display_name"), **io(f"lever:{c['company']}"))
            for c in entries("lever", "companies")]
    out += [AshbySource(b["org"], b.get("company"), **io(f"ashby:{b['org']}"))
            for b in entries("ashby", "boards")]
    out += [SmartRecruitersSource(c["company"], c.get("display_name"), max_postings=c.get("max_postings"),
                                  **io(f"smartrecruiters:{c['company']}"))
            for c in entries("smartrecruiters", "companies")]
    return out


def _prefix(adapter) -> tuple[str, str]:
    """(posting.source, source_id prefix) owned by this adapter, for the lifecycle step."""
    if adapter.name.startswith("greenhouse:"):
        return "greenhouse", adapter.token + ":"
    if adapter.name.startswith("lever:"):
        return "lever", adapter.company + ":"
    if adapter.name.startswith("ashby:"):
        return "ashby", adapter.org + ":"
    if adapter.name.startswith("smartrecruiters:"):
        return "smartrecruiters", adapter.company + ":"
    return adapter.name, ""


TRANSIENT_TYPES = (httpx.TimeoutException, httpx.TransportError, subprocess.TimeoutExpired, TimeoutError,
                   ConnectionError)
TRANSIENT_MESSAGE = re.compile(r"Timeout|HTTP (429|5\d\d)\b")


def is_transient(exc: BaseException) -> bool:
    """True for a timeout or a temporary provider error, worth one more try in the same run.

    Follows the exception's cause chain (providers wrap network errors in LLMError). An LLMError without a
    cause counts when its message names a timeout or HTTP 429 / 5xx. Anything else is permanent.
    """
    from ai.contracts import LLMError

    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, TRANSIENT_TYPES):
            return True
        if isinstance(seen, httpx.HTTPStatusError):
            return seen.response.status_code == 429 or seen.response.status_code >= 500
        if isinstance(seen, LLMError) and seen.__cause__ is None:
            return bool(TRANSIENT_MESSAGE.search(str(seen)))
        seen = seen.__cause__
    return False


def error_type(exc: BaseException) -> str:
    """Name of the root cause's type (e.g. ReadTimeout inside an LLMError), for logs without message text."""
    while exc.__cause__ is not None:
        exc = exc.__cause__
    return type(exc).__name__


def retry_provider():
    """The provider for the retry pass: a fresh one with LLM_RETRY_TIMEOUT_S, or None (= the usual provider)."""
    from ai.llm import make_provider
    from backend.app.config import get_settings

    s = get_settings()
    if s.LLM_RETRY_TIMEOUT_S <= 0:
        return None
    provider = make_provider(s.LLM_PROVIDER)
    if hasattr(provider, "timeout_s"):
        provider.timeout_s = s.LLM_RETRY_TIMEOUT_S
    return provider


def ensure_requirements(session: Session, posting: Posting, provider=None) -> None:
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

    extra = {"provider": provider} if provider is not None else {}  # only the retry pass sets one
    posting.requirements = extract_requirements(posting.description, session=session, **extra).model_dump()


def _ingest_one(session: Session, raw: RawPosting, now: datetime, counts: IngestCounts, provider=None) -> None:
    """Upsert, extract and index one posting inside a savepoint: on any error nothing of it is kept."""
    from ai.rag import index_posting

    with session.begin_nested():
        posting, action = upsert_posting(session, normalize(raw), now)
        if action in ("new", "updated"):
            ensure_requirements(session, posting, provider)
            index_posting(session, posting)
    field = "duplicates" if action == "duplicate" else action
    setattr(counts, field, getattr(counts, field) + 1)


def run_source(session: Session, adapter: SourceAdapter, now: datetime | None = None,
               run: IngestRun | None = None, keep: Callable[[RawPosting], bool] | None = None) -> IngestRun:
    """Ingest one source. A failed fetch marks the run failed and never counts as a miss.

    `keep` (the per-user query filter, ingest/queries.py) skips postings it rejects: not stored, but still seen,
    so the lifecycle never marks them gone.

    Postings that fail with a transient error are retried once after the others (see the module docstring).
    Logs carry the posting id and the error type only, never the error text (it can quote the posting).
    """
    now = now or datetime.now(UTC)
    run = run or IngestRun(source=adapter.name, status="running", started_at=now)
    session.add(run)
    session.flush()
    counts = IngestCounts()
    start = monotonic()
    try:
        raws = list(adapter.fetch())
    except Exception as e:  # noqa: BLE001 - any fetch error = failed run, no lifecycle
        run.status, run.error, run.finished_at = "failed", f"{type(e).__name__}: {e}"[:500], datetime.now(UTC)
        run.counts = counts.model_dump()
        session.commit()
        log_exception("ingest.source", e, level="warning", source=adapter.name, run_id=run.id, status="failed",
                      duration_ms=(monotonic() - start) * 1000)
        return run
    counts.fetched = len(raws)
    counts.skipped_non_canada = getattr(adapter, "skipped_non_canada", 0)
    seen: set[str] = set()
    to_retry: list[RawPosting] = []
    for raw in raws:
        seen.add(raw.source_id)
        if keep is not None and not keep(raw):
            counts.skipped_off_query += 1
            continue
        try:
            _ingest_one(session, raw, now, counts)
        except Exception as e:  # noqa: BLE001 - one bad posting must not stop the run
            if is_transient(e):
                to_retry.append(raw)
                log.info("posting %s failed (%s), retrying at the end of the run", raw.source_id, error_type(e))
            else:
                counts.errors += 1
                log.warning("posting %s failed (%s)", raw.source_id, error_type(e))
    if to_retry:
        provider = retry_provider()
        for raw in to_retry:
            counts.retried += 1
            try:
                _ingest_one(session, raw, now, counts, provider)
                counts.recovered += 1
                log.info("posting %s recovered on retry", raw.source_id)
            except Exception as e:  # noqa: BLE001 - one retry only; the next run tries again
                counts.retry_failed += 1
                counts.errors += 1
                log.warning("posting %s failed again on retry (%s)", raw.source_id, error_type(e))
    source, prefix = _prefix(adapter)
    counts.gone = apply_misses(session, source, prefix, seen, now)
    run.status, run.finished_at, run.counts = "ok", datetime.now(UTC), counts.model_dump()
    session.commit()
    log_event("ingest.source", level="warning" if counts.errors else "info", duration_ms=(monotonic() - start) * 1000,
              source=adapter.name, run_id=run.id, status="ok", run_counts=counts.model_dump())
    return run


def run_ingest(session: Session, sources: list[SourceAdapter] | None = None, now: datetime | None = None,
               rescore: bool = True, keep: Callable[[RawPosting], bool] | None = None) -> list[IngestRun]:
    """Run every source (with `keep`, only postings it accepts are stored), then rescore all users so feeds
    reflect the new catalog."""
    runs = [run_source(session, a, now, keep=keep) for a in (sources if sources is not None else load_sources())]
    if rescore:
        from backend.app.services.jobs import rescore_all

        rescore_all(session)
        session.commit()
    return runs


def check(spec: str) -> dict:
    """`kind:token` -> health of that one board plus a live fetch count. Network reads only; nothing is stored."""
    kind, _, token = spec.partition(":")
    adapter = {"greenhouse": GreenhouseSource, "lever": LeverSource, "ashby": AshbySource,
               "smartrecruiters": SmartRecruitersSource}[kind](token)
    health = adapter.health()
    if health.get("ok"):
        jobs = list(adapter.fetch())
        health["canadian_jobs"] = len(jobs)
        health["skipped_non_canada"] = adapter.skipped_non_canada
    return health


def main() -> None:
    from backend.app.db import session_scope

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", help="greenhouse:<token>, lever:<company>, ashby:<org> or "
                                    "smartrecruiters:<company>; prints health, writes nothing")
    ap.add_argument("--live", action="store_true", help="fetch the public boards even if INGEST_LIVE=false")
    ap.add_argument("--replay", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="rebuild from the payloads saved under var/raw/<day>/ instead of fetching")
    args = ap.parse_args()
    configure()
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
