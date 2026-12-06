"""X19 cache with a simulated-latency fake, per-call tracing counters, and the MLflow mirror's run settings."""

from __future__ import annotations

import sys
import types

import pytest
from sqlalchemy import select

from ai import llm
from ai.extract import CVExtraction
from ai.llm import FakeProvider, complete_json
from backend.app.config import get_settings
from backend.app.models import LLMCall
from evals.contracts import EvalRun
from evals.history import log_to_mlflow, make_run
from evals.x19_cache import run_x19, table


@pytest.fixture
def cache_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("LLM_CACHE", "on")
    get_settings.cache_clear()
    llm.clear_cache()
    llm.reset_call_stats()
    yield tmp_path / "cache"
    llm.clear_cache()
    monkeypatch.undo()
    get_settings.cache_clear()


def _extract(provider, session, cv_text="Python developer, SQL"):
    return complete_json("cv_extract", {"cv_text": cv_text}, CVExtraction, purpose="extract_cv",
                         session=session, provider=provider)


# ---------------------------------------------------------------- X19: which fakes are cached
def test_plain_fake_is_never_cached(session, cache_dir):
    _extract(FakeProvider(), session)
    _extract(FakeProvider(), session)
    assert llm.call_stats()["provider_calls"] == 2 and llm.call_stats()["cache_hits"] == 0
    assert not cache_dir.exists() or not list(cache_dir.glob("*.json"))


def test_fake_with_simulated_latency_is_cached_and_logs_the_hit(session, cache_dir):
    slow = FakeProvider(latency_ms=1)
    first = _extract(slow, session)
    second = _extract(slow, session)
    assert first == second
    stats = llm.call_stats()
    assert (stats["provider_calls"], stats["cache_hits"], stats["errors"]) == (1, 1, 0)
    rows = session.scalars(select(LLMCall).order_by(LLMCall.id)).all()
    assert [r.cache_hit for r in rows] == [False, True]
    assert rows[0].input_tokens and rows[0].output_tokens  # provider call: tokens traced
    assert rows[1].input_tokens is None and rows[1].prompt_version == rows[0].prompt_version  # hit: no tokens


def test_scripted_fake_is_never_cached_even_with_latency(session, cache_dir):
    good = '{"facts": [{"kind": "skill", "value": "sql"}]}'
    scripted = FakeProvider(script=[good, good], latency_ms=1)
    _extract(scripted, session)
    _extract(scripted, session)
    assert scripted.script == [] and llm.call_stats()["cache_hits"] == 0


def test_llm_fake_latency_setting_reaches_the_provider(monkeypatch):
    monkeypatch.setenv("LLM_FAKE_LATENCY_MS", "7")
    get_settings.cache_clear()
    try:
        assert llm.make_provider("fake").latency_ms == 7
    finally:
        monkeypatch.delenv("LLM_FAKE_LATENCY_MS")
        get_settings.cache_clear()


def test_x19_runner_cold_then_warm_with_identical_quality():
    before = get_settings().DATABASE_URL
    results = run_x19(latency_ms=1, suites=["agent"])
    by_phase = {r["phase"]: r for r in results}
    assert by_phase["no-cache"]["cache_hits"] == 0 and by_phase["no-cache"]["provider_calls"] > 0
    assert by_phase["cache-cold"]["provider_calls"] == by_phase["no-cache"]["provider_calls"]
    assert by_phase["cache-warm"]["provider_calls"] == 0
    assert by_phase["cache-warm"]["cache_hits"] == by_phase["no-cache"]["provider_calls"]
    assert all(r["identical"] for r in results)
    assert "| cache-warm | 0 |" in table(results)
    assert get_settings().DATABASE_URL == before  # the runner puts the test settings back


# ---------------------------------------------------------------- MLflow mirror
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
        set_tag=lambda k, v: calls.append(("tag", k, v)))


def _run() -> EvalRun:
    return make_run("agent", "fake:fake-rules-v1/agent_system.v3", "questions.yaml", "abc", 10,
                    {"answer_accuracy": 0.9, "p95_ms": 120.0}, "r1", "[X19:cache] ok")


def test_mlflow_params_carry_tag_prompt_pins_and_provider_model(monkeypatch):
    calls: list = []
    monkeypatch.setitem(sys.modules, "mlflow", _fake_mlflow(calls))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "sqlite:///unused.db")
    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    monkeypatch.setenv("PROMPT_PINS", "cv_extract=1")
    monkeypatch.setenv("LLM_MODEL", "qwen3:8b")
    get_settings.cache_clear()
    try:
        assert log_to_mlflow(_run(), tag="X19:cache") is True
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    params = next(c[1] for c in calls if c[0] == "params")
    assert params["suite"] == "agent" and params["tag"] == "X19:cache"
    assert params["prompt_pins"] == "cv_extract=1"
    assert params["llm_provider"] == "fake" and params["llm_model"] == "qwen3:8b"
    assert ("metrics", {"answer_accuracy": 0.9, "p95_ms": 120.0}) in calls
    assert ("exp", "calibrada-agent") in calls


def test_mlflow_is_a_no_op_when_disabled_or_without_the_package(monkeypatch):
    calls: list = []
    monkeypatch.setitem(sys.modules, "mlflow", _fake_mlflow(calls))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "sqlite:///unused.db")
    monkeypatch.setenv("MLFLOW_DISABLE", "1")
    get_settings.cache_clear()
    assert log_to_mlflow(_run()) is False and calls == []  # MLFLOW_DISABLE: mlflow is never touched

    monkeypatch.setenv("MLFLOW_DISABLE", "0")
    monkeypatch.setitem(sys.modules, "mlflow", None)  # "not installed": import raises ImportError
    get_settings.cache_clear()
    try:
        assert log_to_mlflow(_run()) is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_eval_runner_passes_the_tag_to_mlflow(monkeypatch):
    from evals import run as run_module

    seen = []
    monkeypatch.setattr(run_module, "record_run", lambda run, tag="": seen.append((run.suite, tag)))
    fake_suite = types.SimpleNamespace(run=lambda run_id: [_run()])
    monkeypatch.setattr(run_module.importlib, "import_module", lambda name: fake_suite)
    assert run_module.run_suites(["agent"], "r1", tag="X19:cache") == []
    assert seen == [("agent", "X19:cache")]
