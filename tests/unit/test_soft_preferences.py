"""Graded preferences category: soft title similarity and a salary curve, both explained in plain words."""

import pytest

from ingest.contracts import Requirements
from ml import scorers
from ml.contracts import PostingView, ProfileView
from ml.score import weighted_explanations
from ml.scorers import (
    preference_breakdown,
    salary_preference,
    title_preference,
    title_similarity,
    title_words,
)


def _profile(titles=(), min_salary=None) -> ProfileView:
    return ProfileView(user_id=1, facts=[], target_titles=list(titles), min_salary_cad=min_salary)


def _posting(title="Machine Learning Engineer", salary_max=None, unit="unknown") -> PostingView:
    return PostingView(id=1, title=title, company="Example", location_text="Ottawa, ON", work_mode="hybrid",
                       salary_max=salary_max, salary_unit=unit, requirements=Requirements())


# ------------------------------------------------------------------ titles
def test_abbreviations_expand_and_level_words_drop():
    assert title_words("Sr. ML Engineers") == ["machine", "learning", "engineer"]
    assert title_words("BI Analyst Intern/Co-op") == ["business", "intelligence", "analyst"]


def test_ml_matches_machine_learning_both_ways():
    assert title_similarity("ML Engineer", "Machine Learning Engineer") == 1.0
    assert title_similarity("Machine Learning Engineer", "Senior ML Engineer") == 1.0


def test_ai_engineer_vs_ml_engineer_is_partial():
    value = title_similarity("AI Engineer", "ML Engineer")
    assert 0.2 < value < 1.0


def test_data_analyst_vs_ml_engineer_is_low():
    assert title_similarity("ML Engineer", "Data Analyst") < 0.2


def test_best_target_title_wins_and_is_named():
    value, text = title_preference(_profile(["Data Analyst", "ML Engineer"]), _posting("Machine Learning Engineer"))
    assert value == 1.0
    assert text == "title matches your target 'ML Engineer'"


def test_close_title_says_close():
    value, text = title_preference(_profile(["ML Engineer"]), _posting("Machine Learning Intern (Winter 2027)"))
    assert 0.5 <= value < 1.0
    assert text == "title close to your target 'ML Engineer'"


def test_unrelated_title_says_unlike():
    value, text = title_preference(_profile(["ML Engineer"]), _posting("Registered Nurse"))
    assert value == 0.0
    assert text == "title unlike your target titles"


def test_embedding_similarity_can_raise_the_title_score(monkeypatch):
    """A semantic embedder can rank AI Engineer closer to ML Engineer than word overlap alone does."""
    monkeypatch.setattr(scorers, "embed_one", lambda text: (1.0, 0.0) if "machine" in text else (0.9, 0.43589))
    assert title_similarity("AI Engineer", "ML Engineer") == pytest.approx((0.9 - 0.75) / 0.25)


def test_no_embedder_falls_back_to_word_overlap(monkeypatch):
    def broken(text):
        raise ImportError("fastembed not installed")

    monkeypatch.setattr(scorers, "embed_one", broken)
    assert title_similarity("AI Engineer", "ML Engineer") == pytest.approx(1 / 3)
    assert title_similarity("ML Engineer", "Machine Learning Engineer") == 1.0


# ------------------------------------------------------------------ salary
@pytest.mark.parametrize(("salary_max", "expected"), [
    (120_000, 1.0),          # above the minimum
    (100_000, 1.0),          # exactly the minimum
    (90_000, 2 / 3),         # 0.9 of it
    (80_000, 1 / 3),         # 0.8 of it
    (70_000, 0.0),           # the floor
    (50_000, 0.0),           # well below
])
def test_salary_curve(salary_max, expected):
    value, _ = salary_preference(_profile(min_salary=100_000), _posting(salary_max=salary_max, unit="year"))
    assert value == pytest.approx(expected)


def test_hourly_salary_is_yearly_at_2000_hours():
    value, text = salary_preference(_profile(min_salary=100_000), _posting(salary_max=40, unit="hour"))
    assert value == pytest.approx(1 / 3)  # 80,000 a year = 0.8 of the minimum
    assert text == "pay tops out at 80% of your minimum"


def test_salary_unknown_on_either_side_is_none():
    assert salary_preference(_profile(min_salary=100_000), _posting(salary_max=None)) is None
    assert salary_preference(_profile(min_salary=None), _posting(salary_max=90_000, unit="year")) is None
    assert salary_preference(_profile(min_salary=100_000), _posting(salary_max=90_000, unit="unknown")) is None


# ------------------------------------------------------------------ category + explanation
def test_no_preferences_is_none():
    assert preference_breakdown(_profile(), _posting()) == (None, "")


def test_category_averages_title_and_salary_and_names_both():
    value, text = preference_breakdown(_profile(["ML Engineer"], 100_000),
                                       _posting("Machine Learning Engineer", 80_000, "year"))
    assert value == pytest.approx((1.0 + 1 / 3) / 2)
    assert text == "title matches your target 'ML Engineer'; pay tops out at 80% of your minimum"


def test_explanation_line_says_what_matched():
    cats = {"skills": None, "experience": None, "location": None, "education": None, "domain": None,
            "preferences": 0.8}
    lines = weighted_explanations(cats, "title close to your target 'ML Engineer'")
    pref = next(e for e in lines if e.feature == "preferences")
    assert pref.plain == "Salary and title added 0.80 to the fit (title close to your target 'ML Engineer')"
