"""Run evaluation suites and record every result (runs.jsonl + eval_runs table).

    python -m evals.run                  # all suites
    python -m evals.run --suite matching

Every suite runs even if an earlier one crashes; the command then exits with status 1 and names the crashed
suites (CI relies on this).
"""

from __future__ import annotations

import argparse
import importlib
import logging
import sys
import traceback

from evals.history import new_run_id, record_run

SUITES = ["matching", "agent", "extraction", "retrieval", "rag_quality", "judge_agreement"]


def run_suites(suites: list[str], run_id: str, tag: str = "") -> list[str]:
    """Run and record each suite. Returns the names of suites that crashed or produced no result."""
    failed = []
    for suite in suites:
        try:
            runs = list(importlib.import_module(f"evals.suites.{suite}").run(run_id))
        except Exception:  # noqa: BLE001 - report the crash, keep going with the other suites
            traceback.print_exc()
            print(f"[{suite}] CRASHED (traceback above)")
            failed.append(suite)
            continue
        if not runs:
            print(f"[{suite}] produced no result")
            failed.append(suite)
        for run in runs:
            if tag:
                run.notes = f"[{tag}] {run.notes}".strip()
            record_run(run, tag=tag)
            shown = ", ".join(f"{k}={v:.3f}" for k, v in list(run.metrics.items())[:6])
            print(f"[{run.suite}] {run.variant:<40} n={run.n:<3} {shown}")
    return failed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", choices=SUITES, action="append", help="repeatable; default: all")
    ap.add_argument("--run-id", help="use this run id (the experiment runner sets it)")
    ap.add_argument("--tag", default="", help="prefix added to every run's notes, e.g. 'X04:bge-small'")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    run_id = args.run_id or new_run_id()
    failed = run_suites(args.suite or SUITES, run_id, args.tag)
    print(f"run_id={run_id}")
    if failed:
        print(f"FAILED suites: {', '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
