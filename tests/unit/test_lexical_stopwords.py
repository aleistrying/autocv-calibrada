"""X02: LEXICAL_STOPWORDS switches English stop words off in the lexical scorers only (TF-IDF, BM25)."""

from datetime import timedelta

import pytest

from backend.app.config import get_settings
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.scorers import BM25Scorer, TfidfCosineScorer, lexical_tokens


@pytest.fixture
def stopwords(monkeypatch):
    """Set LEXICAL_STOPWORDS for one test and clear the settings cache on both sides."""

    def set_mode(mode: str) -> None:
        monkeypatch.setenv("LEXICAL_STOPWORDS", mode)
        get_settings.cache_clear()

    yield set_mode
    monkeypatch.delenv("LEXICAL_STOPWORDS", raising=False)
    get_settings.cache_clear()


def _profile(value: str) -> ProfileView:
    return ProfileView(user_id=1, facts=[FactView(id=1, kind="experience", value=value, level=2)])


def _posting(pid: int, text: str) -> PostingView:
    return PostingView(id=pid, title="", company="Example", description=text, city="Ottawa", province="ON",
                       country="CA", work_mode="hybrid", published_at=REFERENCE_NOW - timedelta(days=2),
                       status="active")


def test_default_keeps_stop_words(stopwords):
    stopwords("keep")
    assert lexical_tokens("the analyst and the data") == ["the", "analyst", "and", "the", "data"]


def test_remove_drops_only_stop_words(stopwords):
    stopwords("remove")
    assert lexical_tokens("the analyst and the data") == ["analyst", "data"]
    assert lexical_tokens("c++ and c# for .net") == ["c++", "c#", ".net"]  # skill tokens survive


def test_bm25_ignores_a_shared_stop_word_when_removed(stopwords):
    """Only "the" is shared: keep -> the matching posting scores > 0; remove -> nothing matches, all 0."""
    profile = _profile("the plumbing")
    postings = [_posting(1, "the welding"), _posting(2, "carpentry"), _posting(3, "roofing")]
    stopwords("keep")
    assert BM25Scorer(profile, postings).score(profile, postings[0]) > 0
    stopwords("remove")
    assert BM25Scorer(profile, postings).score(profile, postings[0]) == 0.0


def test_tfidf_scores_stay_in_range_in_both_modes(stopwords):
    profile = _profile("the data analyst with sql")
    postings = [_posting(1, "a data analyst who knows sql"), _posting(2, "the and of")]
    for mode in ("keep", "remove"):
        stopwords(mode)
        scorer = TfidfCosineScorer(postings)
        for p in postings:
            assert 0.0 <= scorer.score(profile, p) <= 1.0


def test_unknown_mode_is_rejected(stopwords):
    stopwords("sometimes")
    with pytest.raises(ValueError):
        get_settings()


def test_env_experiment_compares_each_listed_variant_on_its_own():
    """An env-mode experiment with `variants` reads each scorer's row, not the first row of the suite."""
    from evals.contracts import EvalRun
    from evals.experiments import Experiment, per_variant_rows

    def run(variant: str, value: float) -> EvalRun:
        return EvalRun(run_id="r", suite="matching", variant=variant, dataset="d", dataset_hash="h", git_sha="x",
                       created_at="2026-12-07T00:00:00Z", n=1, metrics={"pr_auc": value})

    exp = Experiment(id="X", title="t", owner="o", status="ready", suites=["matching"], mode="env",
                     baseline={"name": "keep"}, candidates=[{"name": "remove"}], primary_metric="pr_auc",
                     metrics=["pr_auc"], variants=["bm25", "tfidf_cosine"])
    baseline = [run("skill_coverage", 0.1), run("bm25", 0.5), run("tfidf_cosine", 0.6)]
    candidate = {"remove": [run("skill_coverage", 0.1), run("bm25", 0.5), run("tfidf_cosine", 0.7)]}

    rows = per_variant_rows(exp, baseline, candidate)

    assert [(r["candidate"], r["baseline"], r["value"], r["verdict"]) for r in rows] == [
        ("remove/bm25", 0.5, 0.5, "same"), ("remove/tfidf_cosine", 0.6, 0.7, "better")]
