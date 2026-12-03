"""Learned scorer training/loading, and eval run recording."""

import json
from datetime import UTC, datetime

from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import EvalRunRow
from evals.contracts import EvalRun
from evals.history import load_runs, record_run
from ml.fixture_views import REFERENCE_NOW, posting_views, profile_view
from ml.score import active_scorer_name, artifact_path, score_many
from ml.train import train


def test_learned_scorer_trains_loads_and_becomes_active(tmp_path, monkeypatch):
    monkeypatch.setenv("ML_ARTIFACT_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        assert active_scorer_name() == "weighted"  # no artifact yet
        report = train(out_dir=tmp_path)
        assert artifact_path().exists()
        assert 0 < report["thresholds"]["possible"] < report["thresholds"]["strong"] <= 0.95
        assert active_scorer_name() == "learned"
        results = score_many(profile_view("ana"), posting_views(), REFERENCE_NOW)
        assert all(r.active_scorer == "learned" and 0 <= r.fit <= 1 for r in results)
        assert all(len(r.explanations) == 3 for r in results)
        assert {s.name for s in results[0].scorers} >= {"weighted", "learned", "bm25"}
    finally:
        monkeypatch.delenv("ML_ARTIFACT_DIR")
        get_settings.cache_clear()


def test_record_run_writes_jsonl_and_table(session):
    run = EvalRun(run_id="test-run", created_at=datetime.now(UTC), git_sha=None, suite="matching",
                  variant="bm25", dataset="labels_sample.csv", dataset_hash="abc", n=10,
                  metrics={"precision_at_5": 0.8, "ndcg_at_10": 0.7})
    record_run(run, session=session)
    lines = get_settings().path(get_settings().EVAL_HISTORY_PATH).read_text().strip().splitlines()
    assert json.loads(lines[-1])["run_id"] == "test-run"
    assert any(r.run_id == "test-run" for r in load_runs("matching"))
    row = session.scalar(select(EvalRunRow).where(EvalRunRow.run_id == "test-run"))
    assert row.metrics["precision_at_5"] == 0.8
