"""MLflow tracking for every eval and experiment command, best-effort and optional.

Where runs go: MLFLOW_TRACKING_URI if it is set, otherwise a local SQLite store in `mlruns/mlflow.db` at the
repository root (git-ignored), with artifacts next to it in `mlruns/artifacts/`. Open it with

    mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db      (from the repository root)

Nothing is logged, and mlflow is never imported, when MLFLOW_DISABLE=1 (the tests set it) or when mlflow is not
installed (it is in requirements-extras.txt, not in CI). An MLflow error only logs a warning: tracking never
breaks an eval.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from backend.app.config import REPO_ROOT, get_settings

log = logging.getLogger("calibrada.evals")

LOCAL_STORE = REPO_ROOT / "mlruns"


def tracking_uri() -> str | None:
    """The MLflow store to log to, or None when tracking is switched off with MLFLOW_DISABLE."""
    s = get_settings()
    if s.MLFLOW_DISABLE:
        return None
    return s.MLFLOW_TRACKING_URI or f"sqlite:///{LOCAL_STORE / 'mlflow.db'}"


def artifact_root(uri: str) -> Path | None:
    """For a SQLite store, artifacts live in an `artifacts/` folder next to the .db file; else MLflow decides."""
    if not uri.startswith("sqlite:///"):
        return None
    return Path(uri.removeprefix("sqlite:///")).resolve().parent / "artifacts"


def load_mlflow(uri: str):
    """Import mlflow and point it at `uri`. Returns None if mlflow is not installed."""
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")  # keeps a long INFO banner out of eval output
    try:
        import mlflow
    except ImportError:
        log.info("mlflow is not installed, runs are not tracked: pip install -r requirements-extras.txt")
        return None
    if uri.startswith("sqlite:///"):
        Path(uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(uri)
    return mlflow


def use_experiment(mlflow, name: str, uri: str) -> None:
    """Select an experiment, creating it with its artifacts beside the store (not in the current folder)."""
    root = artifact_root(uri)
    get = getattr(mlflow, "get_experiment_by_name", None)
    if root is not None and get is not None and get(name) is None:
        mlflow.create_experiment(name, artifact_location=(root / name).as_uri())
    mlflow.set_experiment(name)


def clean_key(name: str) -> str:
    """MLflow keys allow letters, digits and _ - . / : and spaces; anything else becomes _."""
    return "".join(c if c.isalnum() or c in "_-./: " else "_" for c in name)[:250]


def context_tags(experiment_id: str | None = None) -> dict[str, str]:
    """Tags every live run carries: git commit, author, and the experiment id / PR number when known.

    The experiment id (X23) and the PR number come from MLFLOW_EXPERIMENT_ID / MLFLOW_PR_NUMBER or the caller; an
    unknown one is left out rather than guessed.
    """
    def git(*args: str) -> str:
        try:
            out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5)
            return out.stdout.strip() if out.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    tags = {"git_commit": git("rev-parse", "HEAD"), "author": git("config", "user.name")}
    tags["experiment_id"] = experiment_id or os.environ.get("MLFLOW_EXPERIMENT_ID", "")
    tags["pr_number"] = os.environ.get("MLFLOW_PR_NUMBER", "")
    return {k: v for k, v in tags.items() if v}


def log_markdown_report(experiment: str, run_name: str, text: str, params: dict | None = None,
                        experiment_id: str | None = None) -> bool:
    """Log a suite's markdown report as one run: every numeric table cell becomes a metric, the text an artifact.

    Metric names are `<row label>.<column>`; see evals/md_tables.py for what counts as a number.
    """
    from evals.md_tables import table_metrics

    metrics = table_metrics(text)
    return log_run(experiment, run_name, {"n_metrics": len(metrics), **(params or {})}, metrics,
                   tags={"experiment_id": experiment_id} if experiment_id else None,
                   texts={f"{clean_key(run_name)}.md": text})


def log_run(experiment: str, run_name: str, params: dict, metrics: dict[str, float],
            tags: dict[str, str] | None = None, texts: dict[str, str] | None = None) -> bool:
    """Log one MLflow run: parameters, numeric metrics, tags and text artifacts (file name -> content).

    Returns True if the run was logged. Metric names are cleaned for MLflow; None values are skipped.
    """
    uri = tracking_uri()
    if uri is None:
        return False
    try:
        mlflow = load_mlflow(uri)
        if mlflow is None:
            return False
        use_experiment(mlflow, experiment, uri)
        with mlflow.start_run(run_name=run_name[:250]):
            mlflow.log_params({clean_key(k): str(v)[:500] for k, v in params.items()})
            mlflow.log_metrics({clean_key(k): float(v) for k, v in metrics.items() if v is not None})
            for k, v in (context_tags() | (tags or {})).items():
                mlflow.set_tag(clean_key(k), str(v)[:500])
            for file_name, text in (texts or {}).items():
                mlflow.log_text(text, file_name)
        return True
    except Exception as e:  # noqa: BLE001 - tracking is best-effort
        log.warning("run not logged to MLflow (%s)", e)
        return False
