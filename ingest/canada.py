"""How big is the Canadian catalog? Fetch and normalize every board, count, store nothing, call no LLM.

The daily catalog reads the boards in ingest/sources.yaml. ingest/canada_boards.yaml lists many more public boards
with Canadian postings (Greenhouse, Lever and Ashby). Before those join the daily run (each new posting is sent to
the LLM for requirement extraction, which costs money), this module measures what they would add:

    python scripts/fetch_canada.py                      # live: both lists, raw payloads saved under var/raw/<day>/
    python scripts/fetch_canada.py --replay 2026-12-06  # the same report from the saved payloads, no network

Counts are by board, province, city, work mode and profession group: the 8 groups of ingest/diverse.py, and for
every other title a coarse role ("other: software and data", "other: hospitality and food"...) from OTHER_ROLES.
"Unique" drops postings whose content hash repeats (the same job posted on two boards or twice on one), exactly
as the pipeline's dedupe does. Nothing is written to the database and no posting text is logged.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from backend.app.config import REPO_ROOT
from ingest.diverse import classify_title
from ingest.normalize import normalize
from ingest.sources import archive

log = logging.getLogger("calibrada.canada")
SOURCES_YAML = REPO_ROOT / "ingest" / "sources.yaml"
CANADA_YAML = REPO_ROOT / "ingest" / "canada_boards.yaml"
# Titles outside the 8 groups of ingest/diverse.py get a coarse role, for this report only (first match wins).
OTHER_ROLES: list[tuple[str, str]] = [
    ("hospitality and food", r"\bcook\b|chef|culinary|front desk|front office|guest|housekeep|room attendant|"
                             r"bartender|banquet|concierge|server\b|steward|barista|dishwasher|restaurant|hotel|spa\b|"
                             r"bell ?(person|attendant)|valet|food and beverage|\bf&b\b|reservations|night audit|"
                             r"kitchen|cleaner|\bhost\b|massage|cuisin|serveu|garçon|de table|ménager|accueil|hôte"),
    ("retail and store", r"store|retail|sales associate|stylist|cashier|key ?holder|boutique|merchandis|showroom|"
                         r"détent\w* de clé|vendeu|conseill\w* (aux ventes|de vente)"),
    ("production, inspection and vehicles", r"inspector|inspection|production|labou?rer|operator|vehicle|detailer|"
                                            r"shuttler|painter|estimator|parts associate|last mile|lot attendant|"
                                            r"échantillon|santé sécurité|chantier"),
    ("software and data", r"software|engineer|developer|\bdata\b|machine learning|\bml\b|\bai\b|devops|\bsre\b|"
                          r"security|cloud|infrastructure|architect|technical staff|qa\b|quality assurance|it "),
    ("sales and marketing", r"sales|account (executive|manager)|business development|marketing|growth|brand|"
                            r"partnerships|customer success|seo|content|communications"),
    ("customer support", r"support|customer (service|care|experience)|client service|call cent"),
    ("design and games", r"design|artist|animator|\bux\b|\bui\b|game|level|narrative|producer|\bwriter"),
    ("people, legal and admin", r"recruit|talent|\bhr\b|people|legal|counsel|paralegal|admin|assistant|office|"
                                r"coordinator|receptionist"),
    ("finance, banking and insurance", r"financ|bank|underwrit|insurance|risk|compliance|credit|loan|mortgage|"
                                       r"invest|treasury|fraud|claims|actuar|analyst"),
    ("management and operations", r"manager|director|head of|lead\b|operations|strateg|program|project|chief|"
                                  r"vice president|\bvp\b"),
]


def role_group(title: str) -> str:
    """The profession group of ingest/diverse.py, else "other: <coarse role>", else "other"."""
    group = classify_title(title)
    if group:
        return group
    low = title.lower()
    return next((f"other: {role}" for role, pattern in OTHER_ROLES if re.search(pattern, low)), "other")


def board_lists(sources_yaml: Path = SOURCES_YAML, canada_yaml: Path = CANADA_YAML,
                io: Callable[[str], dict] | None = None) -> dict[str, list]:
    """{"current": adapters of sources.yaml, "added": adapters of canada_boards.yaml not already current}."""
    from ingest.pipeline import board_adapters

    io = io or (lambda name: {})
    current = board_adapters(yaml.safe_load(sources_yaml.read_text(encoding="utf-8")) or {}, io)
    names = {a.name for a in current}
    added = [a for a in board_adapters(yaml.safe_load(canada_yaml.read_text(encoding="utf-8")) or {}, io)
             if a.name not in names]
    return {"current": current, "added": added}


def _count(rows: list[dict]) -> dict:
    """Totals and breakdowns of normalized postings (dicts with title, province, city, work_mode, content_hash)."""
    unique: dict[str, dict] = {}
    for r in rows:
        unique.setdefault(r["content_hash"], r)
    rows = list(unique.values())
    return {
        "unique": len(rows),
        "by_province": dict(Counter(r["province"] or "unknown" for r in rows).most_common()),
        "by_city": dict(Counter(r["city"] or "other / not parsed" for r in rows).most_common()),
        "by_work_mode": dict(Counter(r["work_mode"] for r in rows).most_common()),
        "by_group": dict(Counter(role_group(r["title"]) for r in rows).most_common()),
    }


def measure(lists: dict[str, list]) -> dict:
    """Fetch every adapter (each list in turn), normalize the Canadian postings and count them.

    A board that fails (404, timeout, a missing replay file) is recorded with its error type and skipped.
    """
    report: dict = {"boards": {}}
    rows_by_list: dict[str, list[dict]] = {}
    for list_name, adapters in lists.items():
        rows: list[dict] = []
        for adapter in adapters:
            try:
                raws = list(adapter.fetch())
            except Exception as e:  # noqa: BLE001 - one dead board must not stop the count
                report["boards"][adapter.name] = {"list": list_name, "ok": False, "error": type(e).__name__}
                log.warning("board %s failed (%s)", adapter.name, type(e).__name__)
                continue
            skipped = getattr(adapter, "skipped_non_canada", 0)
            report["boards"][adapter.name] = {"list": list_name, "ok": True, "total": len(raws) + skipped,
                                              "canadian": len(raws)}
            for raw in raws:
                n = normalize(raw)
                rows.append({"board": adapter.name, "title": n.title, "province": n.province, "city": n.city,
                             "work_mode": n.work_mode, "content_hash": n.content_hash})
        rows_by_list[list_name] = rows
    every = [r for rows in rows_by_list.values() for r in rows]
    for name, rows in [*rows_by_list.items(), ("combined", every)]:
        boards = [b for b in report["boards"].values() if name in ("combined", b["list"])]
        report[name] = {"boards_ok": sum(b["ok"] for b in boards), "boards_failed": sum(not b["ok"] for b in boards),
                        "postings_on_boards": sum(b.get("total", 0) for b in boards),
                        "canadian": len(rows), **_count(rows)}
    return report


def run(day: date | None = None, replay: bool = False, raw_root: Path = archive.RAW_DIR,
        sources_yaml: Path = SOURCES_YAML, canada_yaml: Path = CANADA_YAML) -> dict:
    """Live (payloads archived under raw_root/<day>/) or replayed measurement of both board lists."""
    day = day or datetime.now(UTC).date()

    def io(name: str) -> dict:
        if replay:
            return {"get_json": archive.replay_get_json(archive.payload_path(name, day, raw_root))}
        return {"on_payload": archive.saver(name, day, raw_root)}

    report = measure(board_lists(sources_yaml, canada_yaml, io))
    report["day"] = day.isoformat()
    return report
