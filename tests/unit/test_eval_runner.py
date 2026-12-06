"""The eval runner keeps going after a crashed suite and reports it, so the CI eval job can fail on it."""

import types

import evals.run as runner
from evals.contracts import EvalRun


def _suite(runs=None, crash=False):
    def run(run_id):
        if crash:
            raise RuntimeError("boom")
        return runs or []
    return types.SimpleNamespace(run=run)


def test_crashed_and_empty_suites_are_reported_and_the_rest_still_run(monkeypatch, capsys):
    good = EvalRun(run_id="r1", suite="matching", variant="v", dataset="d", dataset_hash="h", git_sha="x",
                   created_at="2026-12-06T00:00:00Z", n=1, metrics={"m": 1.0})
    modules = {"evals.suites.crashes": _suite(crash=True), "evals.suites.empty": _suite(),
               "evals.suites.matching": _suite([good])}
    monkeypatch.setattr(runner.importlib, "import_module", lambda name: modules[name])
    recorded = []
    monkeypatch.setattr(runner, "record_run", lambda run, tag="": recorded.append(run))

    failed = runner.run_suites(["crashes", "empty", "matching"], "r1")

    assert failed == ["crashes", "empty"]
    assert [r.suite for r in recorded] == ["matching"]  # the suite after the crash still ran and was recorded
    out = capsys.readouterr().out
    assert "[crashes] CRASHED" in out and "[empty] produced no result" in out
