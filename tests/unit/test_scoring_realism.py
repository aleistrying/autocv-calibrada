"""Scoring realism: seniority/years, soft skills, old-but-open postings, level-weighted coverage, CV years.

These encode what a real user's hand ratings showed: senior roles were called "strong" for an intern-level
CV, soft skills topped the gap list, and still-open postings older than 30 days were blocked.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from ai.fake_llm import cv_extract, job_extract
from backend.app.models import Posting, User
from backend.app.services import jobs
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.gaps import skill_gaps
from ml.gates import evaluate_gates, gate_experience, seniority
from ml.score import score_many
from ml.scorers import must_coverage
from tests.conftest import pid

TODAY = date(2026, 12, 6)
SKILLS = ["python", "sql", "react"]


def _profile(years: float | None = None, level: int | None = 3, skills=SKILLS) -> ProfileView:
    facts = [FactView(id=i, kind="skill", value=s, level=level) for i, s in enumerate(skills, start=1)]
    if years is not None:
        facts.append(FactView(id=99, kind="experience", value="Professional experience", years=years))
    return ProfileView(user_id=1, facts=facts, locations=["Ottawa, ON"], work_modes=["hybrid"],
                       target_titles=["Software Engineer"])


def _posting(title: str = "Software Engineer", years: float | None = None, must=SKILLS, **kw) -> PostingView:
    base = dict(id=1, title=title, company="Example", city="Ottawa", province="ON", country="CA",
                location_text="Ottawa, ON", work_mode="hybrid", published_at=REFERENCE_NOW - timedelta(days=2),
                status="active", requirements=Requirements(must_skills=list(must), years_experience_min=years))
    base.update(kw)
    return PostingView(**base)


def _gate(gates, name):
    return next(g for g in gates if g.name == name)


# ------------------------------------------------------------------ 1. seniority and years
def test_titles_map_to_seniority():
    assert seniority("Software Engineer II") == "mid"
    assert seniority("Senior Full Stack Engineer") == "senior"
    assert seniority("Software Engineer III") == "senior"
    assert seniority("Data Science Intern") == "entry"
    assert seniority("Staff Accountant") is None  # "Staff" is senior only for engineers/developers/scientists


def test_senior_title_without_years_fact_is_possible_at_most():
    result = score_many(_profile(years=None), [_posting("Senior Full Stack Engineer")], REFERENCE_NOW)[0]
    gate = _gate(result.gates, "experience")
    assert gate.status == "UNKNOWN"
    assert gate.reason == "Needs 5+ years; we couldn't find your years of experience on your CV"
    assert result.fit_label in ("possible", "weak")
    assert result.eligibility != "FAIL"  # an open question, never hidden as blocked


def test_stated_three_years_without_years_fact_is_unknown():
    gate = gate_experience(_profile(years=None), _posting(years=3))
    assert gate.status == "UNKNOWN" and gate.reason.startswith("Needs 3+ years")


def test_intern_title_is_never_penalised():
    for profile in (_profile(years=None), _profile(years=0.5)):
        posting = _posting("Software Engineering Intern", years=3)
        assert _gate(evaluate_gates(profile, posting, REFERENCE_NOW), "experience").status == "PASS"
        result = score_many(profile, [posting], REFERENCE_NOW)[0]
        assert result.fit_label == "strong" and result.eligibility == "PASS"


def test_years_short_by_two_or_more_fails():
    gate = gate_experience(_profile(years=1), _posting(years=5))
    assert gate.status == "FAIL" and gate.reason == "Needs 5+ years; your CV shows 1."
    assert gate_experience(_profile(years=4), _posting(years=5)).status == "PASS"  # short by 1 is fine


def test_mid_title_alone_never_fails():
    assert gate_experience(_profile(years=None), _posting("Software Engineer II")).status == "UNKNOWN"
    assert gate_experience(_profile(years=0), _posting("Software Engineer II")).status == "UNKNOWN"
    assert gate_experience(_profile(years=1), _posting("Software Engineer II")).status == "PASS"


# ------------------------------------------------------------------ 2. soft skills
def test_communication_never_in_gaps_or_missing_skills():
    must = ["python", "communication", "problem solving", "leadership"]
    posting = _posting(must=must)
    profile = _profile(years=3, skills=["sql"])
    result = score_many(profile, [posting], REFERENCE_NOW)[0]
    assert "communication" not in result.missing_skills and "python" in result.missing_skills
    gap_names = {row["skill"] for row in skill_gaps(profile, [posting])}
    assert gap_names == {"python"}


def test_all_soft_must_haves_give_unknown_coverage():
    posting = _posting(must=["communication", "teamwork", "attention to detail", "critical thinking"])
    assert must_coverage(_profile(), posting) is None


# ------------------------------------------------------------------ 3. old but open
def test_old_but_active_posting_is_not_fail():
    old = _posting(published_at=REFERENCE_NOW - timedelta(days=90))
    gate = _gate(evaluate_gates(_profile(years=3), old, REFERENCE_NOW), "posted_window")
    assert gate.status == "PASS" and gate.reason == "Posted 90 days ago; still open."
    fresh, stale = score_many(_profile(years=3), [_posting(), old.model_copy(update={"id": 2})], REFERENCE_NOW)
    assert stale.eligibility != "FAIL" and stale.fit < fresh.fit  # small freshness penalty only
    gone = old.model_copy(update={"status": "gone"})
    assert _gate(evaluate_gates(_profile(years=3), gone, REFERENCE_NOW), "posted_window").status == "FAIL"


def test_old_but_active_posting_stays_in_the_feed(seeded):
    session = seeded
    user = session.scalar(select(User).where(User.email == "ana.demo@example.com"))
    posting = session.get(Posting, pid(session, "fx-005"))  # Ana's top Data Analyst match
    posting.published_at = datetime.now(UTC) - timedelta(days=90)
    session.flush()
    jobs.rescore_user(session, user, force=True)
    feed = jobs.get_feed(session, user)
    item = next(i for i in feed.items if i.posting.id == posting.id)
    assert item.match.eligibility != "FAIL"
    assert posting.id not in [i.posting.id for i in jobs.get_feed(session, user, posted_within_days=30).items]


# ------------------------------------------------------------------ 4. skill levels weight coverage
def test_basic_and_advanced_coverage_differ():
    posting = _posting()
    advanced, working, basic, unlevelled = (must_coverage(_profile(level=lv), posting) for lv in (3, 2, 1, None))
    # No stated level counts fully: discounting it tied fully covered postings with unknown ones (see scorers.py).
    assert (advanced, working, basic, unlevelled) == (1.0, 0.75, 0.5, 1.0)


def test_basic_level_is_a_gap_but_unlevelled_is_not():
    posting = _posting(must=["python", "sql"])
    profile = ProfileView(user_id=1, facts=[FactView(id=1, kind="skill", value="python", level=1),
                                            FactView(id=2, kind="skill", value="sql", level=None)])
    assert {row["skill"] for row in skill_gaps(profile, [posting])} == {"python"}


# ------------------------------------------------------------------ CV and posting extraction (fake rules)
WORDS_CV = "<cv>Software developer with five years of experience building web apps in Python.</cv>"
RANGES_CV = """<cv>Summary
Developer who ships.
Experience
Data Analyst, Example Co
Jun 2021 to Present
Intern, Other Co
2019–2022
Education
B.Sc. Computer Science, 2015 - 2019
</cv>"""


def _years(user: str, version: int) -> list[float]:
    return [f["years"] for f in cv_extract(user, version, today=TODAY)["facts"] if f["kind"] == "experience"]


def test_cv_years_in_words_v3_and_date_ranges_v4():
    assert _years(WORDS_CV, 3) == [5.0] and _years(WORDS_CV, 4) == [5.0]
    # Union of 2019-01..2022-01 and 2021-06..2026-12 (capped at today): 2019-01 to 2026-12 = 7.9 years.
    # The Education range is not counted.
    assert _years(RANGES_CV, 4) == [7.9]
    assert _years("<cv>Experience\nAnalyst, 2021 - present\n</cv>", 4) == [5.9]


def test_cv_date_ranges_only_from_v4_whose_prompt_asks_for_them():
    """The v3 prompt never asks to count date ranges, so the v3 rules must not do it either."""
    assert _years(RANGES_CV, 3) == []
    assert _years("<cv>Experience\nAnalyst, 2021 - present\n</cv>", 3) == []


def test_cv_years_v1_unchanged():
    assert _years(WORDS_CV, 1) == [] and _years(RANGES_CV, 1) == []
    assert _years("<cv>Analyst with 4 years of experience in SQL.</cv>", 1) == [4.0]


def test_job_extract_years_plus_and_range():
    plus = job_extract("<posting>Requirements\n- 5+ years of backend development</posting>", 3)
    span = job_extract("<posting>Requirements\n- 3 to 5 years of backend development</posting>", 3)
    assert plus["years_experience_min"] == 5.0 and span["years_experience_min"] == 3.0


@pytest.mark.parametrize("version", [1, 2, 3])
@pytest.mark.parametrize(("line", "skill", "years"), [("5+ years of Python", "python", 5.0),
                                                      ("3 years of experience with SQL", "sql", 3.0)])
def test_job_extract_years_line_keeps_its_skill(version, line, skill, years):
    out = job_extract(f"<posting>Requirements\n- {line}</posting>", version)
    assert out["years_experience_min"] == years and out["must_skills"] == [skill]
    assert out["evidence"]["must_skills"] == line


@pytest.mark.parametrize(("title", "level"), [
    ("Lead Engineer", "senior"), ("Tech Lead", "senior"), ("Team Lead", "senior"),
    ("Lead Data Scientist", "senior"), ("Team Lead - Payments", "senior"),
    ("Lead Generation Specialist", None), ("Lead-Gen Specialist", None),
    ("Engineering Manager", "senior"), ("Manager, Data Science", "senior"),
    ("Account Manager", None), ("Community Manager", None), ("Social Media Manager", None),
    ("Customer Success Manager", None),
    ("Level 3 Software Engineer", "senior"), ("L3 Software Engineer", "senior"),
    ("Software Engineer, Level III", "senior"), ("Level 2 Analyst", "mid"), ("L2 Support Analyst", "mid"),
    ("Lead Intern", "entry"), ("Junior Engineering Manager", "entry"), ("Level 3 Co-op Student", "entry"),
])
def test_seniority_role_words_and_levels(title, level):
    assert seniority(title) == level


def test_only_true_soft_skills_are_unscored():
    """The "general" taxonomy category also holds real requirements; those must still be scored."""
    from ml.scorers import is_soft

    assert all(is_soft(s) for s in ["communication", "Problem-solving", "team leadership", "detail-oriented"])
    assert not any(is_soft(s) for s in ["project management", "customer service", "stakeholder management",
                                        "technical documentation", "process improvement", "python"])
