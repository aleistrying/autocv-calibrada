"""Run evaluation suites and record every result (runs.jsonl + eval_runs table).

    python -m evals.run                  # all suites
    python -m evals.run --suite matching
"""

from __future__ import annotations

import argparse
import importlib
import logging

from evals.history import new_run_id, record_run

SUITES = ["matching", "agent", "extraction", "retrieval", "rag_quality", "judge_agreement"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", choices=SUITES, action="append", help="repeatable; default: all")
    ap.add_argument("--run-id", help="use this run id (the experiment runner sets it)")
    ap.add_argument("--tag", default="", help="prefix added to every run's notes, e.g. 'X04:bge-small'")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    run_id = args.run_id or new_run_id()
    for suite in args.suite or SUITES:
        for run in importlib.import_module(f"evals.suites.{suite}").run(run_id):
            if args.tag:
                run.notes = f"[{args.tag}] {run.notes}".strip()
            record_run(run)
            shown = ", ".join(f"{k}={v:.3f}" for k, v in list(run.metrics.items())[:6])
            print(f"[{run.suite}] {run.variant:<40} n={run.n:<3} {shown}")
    print(f"run_id={run_id}")


if __name__ == "__main__":
    main()
