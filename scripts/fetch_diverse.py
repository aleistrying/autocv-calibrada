"""Build the cross-profession dataset (ingest/diverse.py) outside the repo.

    python scripts/fetch_diverse.py fetch [--replay YYYY-MM-DD]   # boards in ingest/diverse_boards.yaml
    python scripts/fetch_diverse.py extract [--limit N]           # posting requirements, configured LLM
    python scripts/fetch_diverse.py personas                      # facts of the synthetic CVs, configured LLM
    python scripts/dev.py crossdomain --data DIR                  # the eval on the result

The directory is --out, else DIVERSE_DATA_DIR, else ~/autocv-local/datasets/diverse. It holds raw/<day>/ (the
payloads, for --replay), postings.jsonl, fetch_report.json, postings_extracted.jsonl and personas.jsonl.

Extraction must not cost money: run it on the local model, for example
    LLM_PROVIDER=ollama LLM_MODEL=qwen3:4b LLM_THINK=false LLM_TIMEOUT_S=120 python scripts/fetch_diverse.py extract
(about 8 s per real posting on qwen3:4b; docs/EXPERIMENTS.md, "X12 local models").
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import diverse  # noqa: E402 - needs the repo root on sys.path first

DEFAULT_DIR = Path("~/autocv-local/datasets/diverse")


def out_dir(arg: str | None) -> Path:
    return Path(arg or os.environ.get("DIVERSE_DATA_DIR") or DEFAULT_DIR).expanduser()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "extract", "personas"])
    ap.add_argument("--out", help="dataset directory (outside the repo)")
    ap.add_argument("--replay", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="fetch: rebuild from the payloads saved under raw/<day>/ instead of the network")
    ap.add_argument("--per-board", type=int, default=20, help="fetch: max postings per board and group")
    ap.add_argument("--per-group", type=int, default=70, help="fetch: max postings per group")
    ap.add_argument("--limit", type=int, help="extract: stop after this many postings")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    root = out_dir(args.out)
    if args.step == "fetch":
        rows, report = diverse.fetch(root, per_board_cap=args.per_board, per_group_cap=args.per_group,
                                     day=args.replay, replay=bool(args.replay))
        print(json.dumps({"total": report["total"], "groups": report["groups"]}, indent=2))
    elif args.step == "extract":
        print(json.dumps(diverse.extract(root, args.limit)))
    else:
        personas = diverse.personas(root)
        print(json.dumps({p["key"]: len(p["facts"]) for p in personas}))


if __name__ == "__main__":
    main()
