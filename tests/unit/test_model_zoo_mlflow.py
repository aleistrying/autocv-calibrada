"""Model zoo (evals/model_zoo.py), the shared MLflow helper (evals/tracking.py) and the history backfill."""

from __future__ import annotations

import json
import sys
import types

import pytest

from backend.app.config import get_settings
from evals import model_zoo
from evals.history import make_run
from evals.tracking import log_run


def test_model_zoo_runs_on_fixtures_and_returns_a_row_per_model():
    rows = model_zoo.run_zoo(seeds=(0,), folds=5)
    assert [r["model"] for r in rows] == [model_zoo.BASELINE, *model_zoo.make_models(0)]
    for r in rows:
        assert all(0.0 <= r[m] <= 1.0 for m in model_zoo.METRICS if m != "spearman")
        assert r["n_pairs"] == rows[0]["n_pairs"] > 0
    baseline = rows[0]
    assert baseline["ndcg_at_10_std"] == 0.0  # no training: the same number for every seed
    table = model_zoo.to_markdown(rows, (0,), 5, "labels_sample.csv")
    assert table.count("\n| ") == len(rows) + 1  # header + one line per model


class _Ctx:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False


def _fake_mlflow(calls: list) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        set_tracking_uri=lambda uri: calls.append(("uri", uri)),
        set_experiment=lambda name: calls.append(("exp", name)),
        start_run=lambda run_name: _Ctx(),
        log_params=lambda p: calls.append(("params", p)),
        log_metrics=lambda m: calls.append(("metrics", m)),
        set_tag=lambda k, v: calls.append(("tag", k, v)),
        log_text=lambda text, name: calls.append(("text", name, text)))


def test_log_run_is_a_no_op_with_mlflow_disable(monkeypatch):
    calls: list = []
    monkeypatch.setitem(sys.modules, "mlflow", _fake_mlflow(calls))
    get_settings.cache_clear()  # conftest sets MLFLOW_DISABLE=1
    assert log_run("calibrada-model-zoo", "x", {}, {"m": 1.0}) is False and calls == []


def test_log_run_logs_params_clean_metric_names_and_the_table(monkeypatch, tmp_path):
    calls: list = []
    monkeypatch.setitem(sys.modules, "mlflow", _fake_mlflow(calls))
    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'mlflow.db'}")
    get_settings.cache_clear()
    try:
        assert log_run("calibrada-model-zoo", "kNN (k=5)", {"seeds": [0, 1]},
                       {"kNN (k=5).ndcg@10": 0.9, "skip": None}, texts={"t.md": "| a |"}) is True
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert ("params", {"seeds": "[0, 1]"}) in calls
    assert ("metrics", {"kNN _k_5_.ndcg_10": 0.9}) in calls  # None skipped; ( = ) @ replaced
    assert ("text", "t.md", "| a |") in calls


def test_backfill_imports_each_history_line_once(monkeypatch, tmp_path):
    pytest.importorskip("mlflow")  # extras only: skipped in CI
    from evals.mlflow_backfill import backfill

    history = tmp_path / "runs_fake.jsonl"
    runs = [make_run("matching", v, "labels.csv", "abc", 64, {"ndcg_at_10": 0.9}, "r1") for v in ("bm25", "jaccard")]
    history.write_text("\n".join(json.dumps(json.loads(r.model_dump_json())) for r in runs) + "\n")
    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'mlruns' / 'mlflow.db'}")
    get_settings.cache_clear()
    try:
        assert backfill([history]) == {"runs_fake.jsonl": {"read": 2, "imported": 2, "skipped": 0}}
        assert backfill([history]) == {"runs_fake.jsonl": {"read": 2, "imported": 0, "skipped": 2}}
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
