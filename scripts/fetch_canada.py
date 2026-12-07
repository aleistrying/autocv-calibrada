"""Measure the Canadian catalog: the boards in ingest/sources.yaml plus those in ingest/canada_boards.yaml.

    python scripts/fetch_canada.py                       # live, 1 request/second; payloads saved under var/raw/<day>/
    python scripts/fetch_canada.py --replay 2026-12-06   # the same report from saved payloads, no network
    python scripts/fetch_canada.py --json report.json    # also write the full report (every board, every city)

Fetch and normalize only: no database writes and no LLM calls (ingest/canada.py).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import canada  # noqa: E402 - needs the repo root on sys.path first


def table(report: dict, key: str, top: int = 15) -> str:
    """A Markdown table of one breakdown (`by_province`, ...): current, added and combined, largest first."""
    names = ["current", "added", "combined"]
    combined = report["combined"][key]
    lines = [f"| {key[3:]} | current | added | combined |", "|---|---:|---:|---:|"]
    for value in sorted(combined, key=lambda v: -combined[v])[:top]:
        lines.append(f"| {value} | " + " | ".join(str(report[n][key].get(value, 0)) for n in names) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replay", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="read the payloads saved under var/raw/<day>/ instead of the network")
    ap.add_argument("--json", type=Path, help="write the full report here")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    report = canada.run(day=args.replay, replay=bool(args.replay))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = ["boards_ok", "boards_failed", "postings_on_boards", "canadian", "unique"]
    print(f"Day {report['day']}\n\n| | current | added | combined |\n|---|---:|---:|---:|")
    for r in rows:
        print(f"| {r} | " + " | ".join(str(report[n][r]) for n in ("current", "added", "combined")) + " |")
    for key in ("by_province", "by_city", "by_work_mode", "by_group"):
        print("\n" + table(report, key))
    failed = [name for name, b in report["boards"].items() if not b["ok"]]
    if failed:
        print("\nFailed boards: " + ", ".join(f"{n} ({report['boards'][n]['error']})" for n in failed))


if __name__ == "__main__":
    main()
