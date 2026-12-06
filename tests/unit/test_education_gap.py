"""Education wording: a higher degree lowers the fit instead of blocking, and only explicit rules FAIL.

Synthetic postings and profiles only. Each wording is checked through the fake job_extract rules (every prompt
version) and the education gate, since a real model's output goes through the same gate.
"""

from datetime import UTC, datetime

import pytest

from ai import fake_llm
from ingest.contracts import Requirements
from ml import gates, scorers
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import education_gap, eligibility, evaluate_gates, gate_education
from ml.scorers import EDUCATION_GAP_PENALTY, WeightedScorer

NOW = datetime(2026, 12, 6, tzinfo=UTC)
VERSIONS = [1, 2, 3]

PURSUING = """Requirements:
- Currently pursuing a Bachelor's or Master's degree in Computer Science or a related field
- Experience with Python
"""
PURSUING_GRAD = """Requirements:
- Currently enrolled in an MS or PhD program in Machine Learning
- Experience with Python
"""
YEARS_SHORTCUT = """Requirements:
- 4+ years of engineering experience (or 3+ with a Master's) building systems in Python
"""
PREFERRED = """Requirements:
- Experience with Python
- Master's degree in Statistics preferred
"""
REQUIRED = """Requirements:
- Experience with Python
- Master's degree in Statistics required
"""


def _profile(*education: str) -> ProfileView:
    facts = [FactView(id=1, kind="skill", value="python")]
    facts += [FactView(id=i + 2, kind="education", value=v) for i, v in enumerate(education)]
    return ProfileView(user_id=1, facts=facts)


def _posting(text: str, version: int, title: str = "Machine Learning Engineer") -> PostingView:
    reqs = Requirements(**fake_llm.job_extract(f"<posting>{text}</posting>", version))
    return PostingView(id=1, title=title, company="Example Co", requirements=reqs, published_at=NOW)


BACHELOR = _profile("bachelor")


# ------------------------------------------------------------------ extraction (fake rules, every version)
@pytest.mark.parametrize("v", VERSIONS)
def test_several_degrees_on_one_line_give_the_lowest(v):
    assert _posting(PURSUING, v).requirements.education_min == "bachelor"


@pytest.mark.parametrize("v", VERSIONS)
def test_degree_that_only_shortens_the_years_is_not_an_education_requirement(v):
    reqs = _posting(YEARS_SHORTCUT, v).requirements
    assert reqs.education_min is None
    assert reqs.years_experience_min == 4


# ------------------------------------------------------------------ gate, end to end from the posting text
@pytest.mark.parametrize("v", VERSIONS)
@pytest.mark.parametrize("text", [PURSUING, PURSUING_GRAD])
def test_pursuing_a_degree_is_student_status_not_a_degree_fail(text, v):
    gate = gate_education(BACHELOR, _posting(text, v))
    assert gate.status == "UNKNOWN"
    assert "current students" in gate.reason


@pytest.mark.parametrize("v", VERSIONS)
def test_preferred_degree_is_not_a_requirement(v):
    posting = _posting(PREFERRED, v)
    gate = gate_education(BACHELOR, posting)
    assert gate.status == "PASS" and not education_gap(gate)


@pytest.mark.parametrize("v", VERSIONS)
def test_required_higher_degree_lowers_the_fit_and_does_not_block(v, monkeypatch):
    posting = _posting(REQUIRED, v)
    gate = gate_education(BACHELOR, posting)
    assert gate.status == "PASS" and education_gap(gate)
    assert gate.reason == "Asks for a master's; you have a bachelor's: many still consider you."
    assert eligibility(evaluate_gates(BACHELOR, posting, NOW)) != "FAIL"

    scorer = WeightedScorer(NOW)
    with_penalty = scorer.score(BACHELOR, posting)
    monkeypatch.setattr(scorers, "EDUCATION_GAP_PENALTY", 0.0)
    assert scorer.score(BACHELOR, posting) - with_penalty == pytest.approx(EDUCATION_GAP_PENALTY)


def test_required_degree_the_user_has_passes_without_penalty():
    gate = gate_education(_profile("MSc"), _posting(REQUIRED, 3))
    assert gate.status == "PASS" and not education_gap(gate)


def test_preference_off_hides_higher_degree_jobs(monkeypatch):
    monkeypatch.setattr(gates, "SHOW_HIGHER_DEGREE_JOBS", False)
    assert gate_education(BACHELOR, _posting(REQUIRED, 3)).status == "FAIL"


# ------------------------------------------------------------------ the two explicit hard FAILs
@pytest.mark.parametrize("title, need", [
    ("Registered Nurse, Surgical Unit", "bachelor"),
    ("Corporate Lawyer", "bachelor"),
    ("Project Engineer (P.Eng.)", "bachelor"),
    ("Intern Architect", "master"),
])
def test_regulated_roles_keep_the_degree_fail(title, need):
    reqs = Requirements(education_min=need, evidence={"education_min": "Degree required for registration"})
    posting = PostingView(id=1, title=title, company="Example Co", requirements=reqs)
    assert gate_education(_profile("college diploma"), posting).status == "FAIL"


@pytest.mark.parametrize("title", ["ML Engineer, Marketplace", "Solutions Architect", "Software Engineer Intern"])
def test_unregulated_titles_get_the_penalty_not_a_fail(title):
    reqs = Requirements(education_min="master", evidence={"education_min": "Master's degree required"})
    posting = PostingView(id=1, title=title, company="Example Co", requirements=reqs)
    assert gate_education(BACHELOR, posting).status == "PASS"


PROGRAM_ONLY = "Only open to students enrolled in the Example College co-op program (bachelor's level)"


def test_program_only_posting_fails_for_a_non_student():
    reqs = Requirements(education_min="bachelor", evidence={"education_min": PROGRAM_ONLY})
    posting = PostingView(id=1, title="Data Co-op Student", company="Example Co", requirements=reqs)
    assert gate_education(BACHELOR, posting).status == "FAIL"


def test_program_only_posting_is_unknown_for_a_current_student():
    reqs = Requirements(education_min="bachelor", evidence={"education_min": PROGRAM_ONLY})
    posting = PostingView(id=1, title="Data Co-op Student", company="Example Co", requirements=reqs)
    student = _profile("BSc Computer Science, expected 2027")
    assert gate_education(student, posting).status == "UNKNOWN"
