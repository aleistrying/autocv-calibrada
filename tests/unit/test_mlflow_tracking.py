"""Report-style suites log to MLflow, and the EXPERIMENTS.md backfill never fakes time or imports twice."""

import importlib.util
import time
from pathlib import Path

import pytest

pytest.importorskip("mlflow")

from backend.app.config import get_settings  # noqa: E402
from evals.md_tables import table_metrics  # noqa: E402
from evals.tracking import log_markdown_report  # noqa: E402

REPORT = """## X99 demo

| arm | recall | ms/CV | damaged | note |
|---|---:|---:|---:|---|
| rules | 84% | 4 | 0/1464 | today |
| model | 72% | 270 | 133/1464 | candidate |
"""


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'm.db'}")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_table_metrics_reads_numbers_and_leaves_text():
    assert table_metrics(REPORT) == {"rules.recall": 84.0, "rules.ms/CV": 4.0, "model.recall": 72.0,
                                     "model.ms/CV": 270.0}


def test_report_run_has_params_metrics_tags_and_artifact(store):
    import mlflow

    assert log_markdown_report("calibrada-x99", "report", REPORT, {"dataset": "demo"}, experiment_id="X99")
    client = mlflow.MlflowClient()
    run = client.search_runs([client.get_experiment_by_name("calibrada-x99").experiment_id])[0]
    assert run.data.params["dataset"] == "demo"
    assert run.data.metrics["model.recall"] == 72.0
    assert run.data.tags["experiment_id"] == "X99"
    assert "report.md" in [a.path for a in client.list_artifacts(run.info.run_id)]


def test_docs_backfill_keeps_the_original_date_in_a_tag_and_is_idempotent(store):
    import mlflow

    doc = store / "EXPERIMENTS.md"
    doc.write_text("## X99 result: demo (2026-12-07)\n\n" + REPORT.split("\n", 2)[2], encoding="utf-8")
    spec = importlib.util.spec_from_file_location("mlflow_backfill_script",
                                                  Path(__file__).parents[2] / "scripts" / "mlflow_backfill.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.backfill_docs(doc)["imported"] == 2
    assert script.backfill_docs(doc)["imported"] == 0
    client = mlflow.MlflowClient()
    runs = client.search_runs([client.get_experiment_by_name("calibrada-doc-X99").experiment_id])
    assert len(runs) == 2
    assert {r.data.tags["source_date"] for r in runs} == {"2026-12-07"}
    assert all(r.data.tags["backfilled"] == "true" and r.data.tags["experiment_id"] == "X99" for r in runs)
    assert all(abs(r.info.start_time - time.time() * 1000) < 120_000 for r in runs)  # import time, not 2026-12-07
