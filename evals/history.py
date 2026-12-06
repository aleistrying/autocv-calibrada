"""Record and load evaluation runs: evals/history/runs.jsonl (committed) + the eval_runs table (Lab page)."""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

from backend.app.config import REPO_ROOT, get_settings
from evals.contracts import EvalRun

log = logging.getLogger("calibrada.evals")


def history_path() -> Path:
    return get_settings().path(get_settings().EVAL_HISTORY_PATH)


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]


def git_sha() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                             timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def dataset_hash(*paths: Path) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:16]


def make_run(suite: str, variant: str, dataset: str, data_hash: str, n: int, metrics: dict[str, float],
             run_id: str, notes: str = "") -> EvalRun:
    return EvalRun(run_id=run_id, created_at=datetime.now(UTC), git_sha=git_sha(), suite=suite, variant=variant,
                   dataset=dataset, dataset_hash=data_hash, n=n,
                   metrics={k: round(float(v), 4) for k, v in metrics.items()}, notes=notes)


def record_run(run: EvalRun, session=None, tag: str = "") -> None:
    """Append to runs.jsonl AND insert into eval_runs (the DB insert is skipped with a warning if it fails).

    `tag` is the `--tag` of the eval command (for example "X04:bge-small"); it only reaches MLflow, because
    runs.jsonl and eval_runs already carry it at the start of `notes`."""
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(run.model_dump_json() + "\n")
    from backend.app.db import SessionLocal
    from backend.app.models import EvalRunRow

    row = EvalRunRow(**run.model_dump())
    try:
        if session is not None:
            session.add(row)
            session.commit()
        else:
            with SessionLocal() as own:
                own.add(row)
                own.commit()
    except Exception as e:  # noqa: BLE001 - jsonl is the source of truth; the table is a mirror
        log.warning("eval run not inserted into eval_runs (%s). Run migrations: python scripts/dev.py db", e)
    log_to_mlflow(run, tag)


def run_settings() -> dict[str, str]:
    """The settings that decide what a run measured: which models answered and which prompt versions were pinned.
    Settings values only (never a key or a prompt); an empty model means the provider's default."""
    s = get_settings()
    return {"llm_provider": s.LLM_PROVIDER, "llm_model": s.LLM_MODEL or "(provider default)",
            "judge_provider": s.JUDGE_PROVIDER or "(same as llm)",
            "judge_model": (s.JUDGE_MODEL or "(provider default)") if s.JUDGE_PROVIDER else "(same as llm)",
            "embed_provider": s.EMBED_PROVIDER, "prompt_pins": s.PROMPT_PINS or "(latest)",
            "llm_cache": s.LLM_CACHE}


def log_to_mlflow(run: EvalRun, tag: str = "") -> bool:
    """Optional mirror to MLflow when MLFLOW_TRACKING_URI is set. Never required; never breaks an eval.

    One MLflow experiment per suite ("calibrada-<suite>"), one MLflow run per variant, with the dataset hash,
    git sha and our run id as parameters, so MLflow's compare view lines up with runs.jsonl and the Lab.
    The tag, prompt pins and provider/model settings are parameters too, so two runs of an experiment can be
    told apart in MLflow without opening runs.jsonl.
    """
    uri = get_settings().MLFLOW_TRACKING_URI
    if not uri:
        return False
    try:
        import mlflow
    except ImportError:
        log.warning("MLFLOW_TRACKING_URI is set but mlflow is not installed: pip install -r requirements-extras.txt")
        return False
    try:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(f"calibrada-{run.suite}")
        with mlflow.start_run(run_name=run.variant[:250]):
            mlflow.log_params({"suite": run.suite, "variant": run.variant[:250], "dataset": run.dataset,
                               "dataset_hash": run.dataset_hash, "git_sha": run.git_sha or "", "run_id": run.run_id,
                               "n": run.n, "tag": tag or "(none)", **run_settings()})
            mlflow.log_metrics(run.metrics)
            if run.notes:
                mlflow.set_tag("notes", run.notes[:500])
        return True
    except Exception as e:  # noqa: BLE001 - tracking is best-effort
        log.warning("eval run not logged to MLflow (%s)", e)
        return False


def load_runs(suite: str | None = None) -> list[EvalRun]:
    path = history_path()
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        runs = [EvalRun(**json.loads(line)) for line in f if line.strip()]
    return [r for r in runs if suite is None or r.suite == suite]
