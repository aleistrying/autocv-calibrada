"""Put every past result into MLflow: the eval history and the result tables of docs/EXPERIMENTS.md.

    python scripts/mlflow_backfill.py                  # both sources, into the store evals/tracking.py picks
    python scripts/mlflow_backfill.py --only docs      # or: history
    python scripts/mlflow_backfill.py PATH [PATH ...]  # other runs.jsonl files in the history format

MLflow's start time is the import time (time is never faked). The original date of each result is the tag
`source_date` (YYYY-MM-DD, empty when the source has none), `source` names the file and section, and every run
carries `backfilled=true`. One run per history line, and one per row of each result table in the write-up, with
the columns that hold numbers as metrics and the others as parameters. Idempotent: a run whose `source_key` is
already in the experiment is skipped. Table cells that are not plain numbers ("0/1464", "n/a") stay as parameters.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import REPO_ROOT  # noqa: E402
from evals.history import history_path  # noqa: E402
from evals.md_tables import parse_tables, row_values  # noqa: E402
from evals.mlflow_backfill import backfill as backfill_history  # noqa: E402
from evals.tracking import clean_key, load_mlflow, tracking_uri, use_experiment  # noqa: E402

DOC = REPO_ROOT / "docs" / "EXPERIMENTS.md"
SKIP_SECTIONS = ("metrics glossary",)  # definitions, not results
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
XID = re.compile(r"\b(X\d{2})\b")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def section_of(table, h2: str) -> str:
    return table.heading or h2


def doc_runs(path: Path = DOC) -> tuple[list[dict], list[str]]:
    """One dict per table row (experiment, name, params, metrics, tags), and the tables that had no numbers."""
    text = path.read_text(encoding="utf-8")
    heading_lines = [(i + 1, ln) for i, ln in enumerate(text.splitlines()) if ln.startswith("#")]
    runs, unparsed = [], []
    for ti, table in enumerate(parse_tables(text)):
        if any(s in table.heading.lower() for s in SKIP_SECTIONS):
            continue
        if not any(table.numeric):
            unparsed.append(f"{table.heading} (line {table.line})")
            continue
        # The date and experiment id come from the heading, else the nearest H2 above it.
        h2 = next((ln.lstrip("#").strip() for n, ln in reversed(heading_lines)
                   if n < table.line and ln.startswith("## ") and not ln.startswith("###")), table.heading)
        date = (DATE.search(table.heading) or DATE.search(h2) or [None, ""])[1]
        xid = (XID.search(table.heading) or XID.search(h2) or [None, ""])[1]
        experiment = f"calibrada-doc-{xid}" if xid else f"calibrada-doc-{slug(h2)}"
        for ri, row in enumerate(table.rows):
            params, metrics = row_values(table, row)
            if not metrics:
                continue
            key = f"docs/EXPERIMENTS.md|{slug(table.heading)}|t{ti}|r{ri}"
            tags = {"source": f"docs/EXPERIMENTS.md, section '{table.heading}' (line {table.line})",
                    "source_date": date, "source_key": key, "backfilled": "true", "table_row": row[0]}
            if xid:
                tags["experiment_id"] = xid
            runs.append({"experiment": experiment, "name": row[0][:250] or f"row{ri}",
                         "params": {"section": table.heading[:250], **params}, "metrics": metrics, "tags": tags})
    return runs, unparsed


def backfill_docs(path: Path = DOC) -> dict:
    uri = tracking_uri()
    if uri is None:
        raise SystemExit("MLFLOW_DISABLE is set: nothing to backfill into")
    mlflow = load_mlflow(uri)
    if mlflow is None:
        raise SystemExit("mlflow is not installed: pip install -r requirements-extras.txt")
    from mlflow.entities import Metric, Param, RunTag

    client = mlflow.MlflowClient()
    runs, unparsed = doc_runs(path)
    seen: dict[str, set[str]] = {}
    imported = skipped = 0
    for r in runs:
        use_experiment(mlflow, r["experiment"], uri)
        exp_id = mlflow.get_experiment_by_name(r["experiment"]).experiment_id
        if exp_id not in seen:
            keys, token = set(), None
            while True:
                page = client.search_runs([exp_id], max_results=1000, page_token=token)
                keys |= {x.data.tags["source_key"] for x in page if "source_key" in x.data.tags}
                token = page.token
                if not token:
                    break
            seen[exp_id] = keys
        if r["tags"]["source_key"] in seen[exp_id]:
            skipped += 1
            continue
        now = int(time.time() * 1000)
        run = client.create_run(exp_id, start_time=now, run_name=r["name"],
                                tags={clean_key(k): v[:500] for k, v in r["tags"].items()})
        client.log_batch(run.info.run_id,
                         metrics=[Metric(clean_key(k), v, now, 0) for k, v in r["metrics"].items()],
                         params=[Param(clean_key(k), str(v)[:500]) for k, v in r["params"].items()],
                         tags=[RunTag("backfilled", "true")])
        client.set_terminated(run.info.run_id, end_time=now)
        seen[exp_id].add(r["tags"]["source_key"])
        imported += 1
    return {"rows": len(runs), "imported": imported, "skipped": skipped, "experiments":
            len({r["experiment"] for r in runs}), "tables_without_numbers": unparsed}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path, help="extra history files; default: EVAL_HISTORY_PATH")
    ap.add_argument("--only", choices=("history", "docs"))
    args = ap.parse_args()
    print(f"MLflow store: {tracking_uri()}")
    if args.only != "docs":
        for name, c in backfill_history(args.paths or [history_path()]).items():
            print(f"{name}: {c['read']} lines, {c['imported']} imported, {c['skipped']} already there")
    if args.only != "history":
        c = backfill_docs()
        print(f"docs/EXPERIMENTS.md: {c['rows']} table rows in {c['experiments']} experiments, "
              f"{c['imported']} imported, {c['skipped']} already there")
        for t in c["tables_without_numbers"]:
            print(f"  no numeric column, not imported: {t}")


if __name__ == "__main__":
    main()
