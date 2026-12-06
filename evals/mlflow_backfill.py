"""Import eval run histories (runs.jsonl lines) into MLflow, so runs made before tracking show up in the UI.

    python -m evals.mlflow_backfill                       # the repo's history (EVAL_HISTORY_PATH)
    python -m evals.mlflow_backfill PATH [PATH ...]       # other histories in the same format, e.g. a local run

Each line becomes one MLflow run in "calibrada-<suite>", like a live run, with its original time as the start
time, tagged `backfilled_from=<file name>`. A line already in MLflow (same run id, suite, variant and time,
whether it was logged live or backfilled before) is skipped, so running this twice imports nothing new.
The store is the one evals/tracking.py picks (MLFLOW_TRACKING_URI, else the local git-ignored mlruns/).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evals.contracts import EvalRun
from evals.history import history_key, history_path
from evals.tracking import clean_key, load_mlflow, tracking_uri, use_experiment


def read_history(path: Path) -> list[EvalRun]:
    with open(path, encoding="utf-8") as f:
        return [EvalRun(**json.loads(line)) for line in f if line.strip()]


def existing_keys(client, experiment_id: str) -> set[str]:
    """history_key tags of every run already in one MLflow experiment."""
    keys, token = set(), None
    while True:
        page = client.search_runs([experiment_id], max_results=1000, page_token=token)
        keys |= {r.data.tags["history_key"] for r in page if "history_key" in r.data.tags}
        token = page.token
        if not token:
            return keys


def backfill(paths: list[Path]) -> dict[str, dict[str, int]]:
    """Import every file; returns {file name: {"read": n, "imported": n, "skipped": n}}."""
    uri = tracking_uri()
    if uri is None:
        raise SystemExit("MLFLOW_DISABLE is set: nothing to backfill into")
    mlflow = load_mlflow(uri)
    if mlflow is None:
        raise SystemExit("mlflow is not installed: pip install -r requirements-extras.txt")
    from mlflow.entities import Metric, Param

    client = mlflow.MlflowClient()
    seen: dict[str, set[str]] = {}  # experiment id -> history keys already there
    counts = {}
    for path in paths:
        runs = read_history(path)
        imported = 0
        for run in runs:
            experiment = f"calibrada-{run.suite}"
            use_experiment(mlflow, experiment, uri)
            exp_id = mlflow.get_experiment_by_name(experiment).experiment_id
            if exp_id not in seen:
                seen[exp_id] = existing_keys(client, exp_id)
            key = history_key(run)
            if key in seen[exp_id]:
                continue
            ms = int(run.created_at.timestamp() * 1000)
            tags = {"history_key": key, "backfilled_from": path.name}
            if run.notes:
                tags["notes"] = run.notes[:500]
            created = client.create_run(exp_id, start_time=ms, run_name=run.variant[:250],
                                        tags={clean_key(k): v for k, v in tags.items()})
            params = {"suite": run.suite, "variant": run.variant[:250], "dataset": run.dataset,
                      "dataset_hash": run.dataset_hash, "git_sha": run.git_sha or "", "run_id": run.run_id,
                      "n": run.n, "tag": "(backfill)"}
            client.log_batch(created.info.run_id,
                             metrics=[Metric(clean_key(k), float(v), ms, 0) for k, v in run.metrics.items()],
                             params=[Param(k, str(v)) for k, v in params.items()])
            client.set_terminated(created.info.run_id, end_time=ms)
            seen[exp_id].add(key)
            imported += 1
        counts[path.name] = {"read": len(runs), "imported": imported, "skipped": len(runs) - imported}
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path, help="history files; default: EVAL_HISTORY_PATH")
    args = ap.parse_args()
    paths = args.paths or [history_path()]
    print(f"MLflow store: {tracking_uri()}")
    for name, c in backfill(paths).items():
        print(f"{name}: {c['read']} lines, {c['imported']} imported, {c['skipped']} already there")


if __name__ == "__main__":
    main()
