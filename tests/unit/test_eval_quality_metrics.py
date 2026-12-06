"""Groundedness/faithfulness suite, precision/recall metrics, the experiment registry and the MLflow mirror."""

import sys
import types
from datetime import UTC, datetime

import pytest

from backend.app.config import Settings, get_settings
from evals.contracts import EvalRun
from evals.experiments import Experiment, Variant, delta_table, load_registry
from evals.history import log_to_mlflow
from evals.metrics import binary_prf, context_precision, context_recall, set_prf


def test_set_and_binary_precision_recall():
    assert set_prf({"sql", "python"}, {"sql", "excel"}) == pytest.approx((0.5, 0.5, 0.5))
    assert set_prf(set(), set()) == (1.0, 1.0, 1.0)
    p, r, f1 = binary_prf([1, 1, 0, 0], [1, 0, 1, 0])
    assert (p, r, f1) == pytest.approx((0.5, 0.5, 0.5))


def test_context_precision_rewards_relevant_first():
    assert context_precision([True, True, False]) == 1.0
    assert context_precision([False, True]) == pytest.approx(0.5)
    assert context_precision([False, False]) == 0.0
    assert context_recall({1, 2}, {2, 3}) == 0.5


def test_rag_quality_suite_reports_groundedness_and_faithfulness():
    from evals.suites.rag_quality import run

    [result] = run("test-rag-quality")
    m = result.metrics
    for key in ["answered_rate", "citation_rate", "groundedness", "faithfulness", "unsupported_claim_rate",
                "answer_relevancy"]:
        assert 0.0 <= m[key] <= 1.0, key
    assert m["faithfulness"] + m["unsupported_claim_rate"] == pytest.approx(1.0)
    assert result.n >= 5


def test_fake_faithfulness_judge_flags_an_invented_claim():
    from ai.judge import judge_faithfulness

    answer = "The Data Analyst job pays $70,000. It includes free helicopter rides."
    out = judge_faithfulness("What does it pay?", answer, ["[1] Data Analyst - Shopper Co: Salary $70,000 per year."])
    assert [c.supported for c in out.claims] == [True, False]
    assert out.faithfulness == 0.5


def test_registry_is_valid_and_ready_experiments_use_real_settings():
    registry = load_registry()
    ids = [e.id for e in registry]
    assert len(ids) == len(set(ids)) and len(ids) >= 15
    suites = {"matching", "agent", "extraction", "retrieval", "rag_quality", "judge_agreement"}
    known = set(Settings.model_fields)
    for e in registry:
        assert set(e.suites) <= suites, e.id
        assert e.primary_metric in e.metrics, e.id
        if e.status == "planned":
            assert e.flag, f"{e.id} must say which flag to implement"
        if e.status == "ready" and e.mode == "env":
            for v in [e.baseline, *e.candidates]:
                assert set(v.env) <= known, f"{e.id}: unknown setting in {v.env}"


def _run(metrics: dict) -> EvalRun:
    return EvalRun(run_id="r", created_at=datetime.now(UTC), suite="agent", variant="v", dataset="d",
                   dataset_hash="h", n=1, metrics=metrics)


def test_delta_table_knows_lower_is_better_for_latency():
    exp = Experiment(id="T", title="t", owner="o", status="ready", suites=["agent"], mode="env",
                     baseline=Variant(name="a"), candidates=[Variant(name="b")], primary_metric="answer_accuracy",
                     metrics=["answer_accuracy", "p95_ms"])
    rows = delta_table(exp, [_run({"answer_accuracy": 0.8, "p95_ms": 900})],
                       {"b": [_run({"answer_accuracy": 0.9, "p95_ms": 1200})]})
    verdicts = {r["metric"]: r["verdict"] for r in rows}
    assert verdicts == {"answer_accuracy": "better", "p95_ms": "worse"}


def test_mlflow_mirror_is_optional_and_logs_when_configured(monkeypatch):
    run = _run({"answer_accuracy": 0.9})
    assert log_to_mlflow(run) is False  # MLFLOW_DISABLE=1 in the tests -> no-op

    calls = []
    fake = types.SimpleNamespace(
        set_tracking_uri=lambda uri: calls.append(("uri", uri)),
        set_experiment=lambda name: calls.append(("exp", name)),
        start_run=lambda run_name: types.SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None),
        log_params=lambda p: calls.append(("params", p["suite"])),
        log_metrics=lambda m: calls.append(("metrics", m)),
        set_tag=lambda k, v: None)

    class _Ctx:
        def __enter__(self):
            return None

        def __exit__(self, *a):
            return False

    fake.start_run = lambda run_name: _Ctx()
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "sqlite:///unused.db")
    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    get_settings.cache_clear()
    try:
        assert log_to_mlflow(run) is True
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert ("exp", "calibrada-agent") in calls and ("metrics", {"answer_accuracy": 0.9}) in calls
