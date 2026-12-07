"""Matching rules the project owner asked for, written as regression tests on synthetic profiles and postings.

They came from comparing AutoCV's labels with the 1-5 scores of the owner's job tracker (evals/agreement.py).
Those scores come from the tracker's own formula, not from a person's judgement; the rules below are the
owner's, stated after reading that comparison.
Cases already pinned in test_scoring_realism.py are not repeated here; each test below adds a new angle:

(a) a posting that states 5+ years is never "strong" for an intern-level CV with no years;
(b) soft skills never appear as gaps;
(c) a still-open old posting is shown, ranked below an equal fresh one;
(d) a full skill match outranks a half match at the same gates;
(e) a basic-level skill counts less than an advanced one;
(f) an unknown gate is never a silent FAIL.

If one of these fails, it is marked xfail with the reason instead of changing scoring to make it pass.
"""

from datetime import timedelta

import pytest

from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.gaps import skill_gaps
from ml.gates import evaluate_gates
from ml.score import score_many

SKILLS = ["python", "sql", "react"]


def _profile(years: float | None = None, level: int | None = 3, skills=SKILLS) -> ProfileView:
    facts = [FactView(id=i, kind="skill", value=s, level=level) for i, s in enumerate(skills, start=1)]
    if years is not None:
        facts.append(FactView(id=99, kind="experience", value="Professional experience", years=years))
    return ProfileView(user_id=1, facts=facts, locations=["Ottawa, ON"], work_modes=["hybrid"],
                       target_titles=["Software Engineer"])


def _posting(pid: int = 1, title: str = "Software Engineer", must=SKILLS, years: float | None = None,
             **kw) -> PostingView:
    reqs = kw.pop("requirements", None) or Requirements(must_skills=list(must), years_experience_min=years)
    base = dict(id=pid, title=title, company="Example", city="Ottawa", province="ON", country="CA",
                location_text="Ottawa, ON", work_mode="hybrid", published_at=REFERENCE_NOW - timedelta(days=2),
                status="active", requirements=reqs)
    base.update(kw)
    return PostingView(**base)


def _shown_label(result) -> str:
    """What the user sees: a FAIL gate shows as blocked."""
    return "blocked" if result.eligibility == "FAIL" else result.fit_label


# ------------------------------------------------------------------ (a) stated 5+ years, intern-level CV
@pytest.mark.parametrize("title", ["Software Engineer", "Data Analyst", "Backend Developer"])
def test_stated_five_years_is_never_strong_for_an_intern_cv_without_years(title):
    """test_scoring_realism covers a *senior title*; here the title is neutral and only the text says 5+."""
    intern = _profile(years=None, level=1)
    posting = _posting(title=title, years=5)
    result = score_many(intern, [posting], REFERENCE_NOW)[0]
    assert result.fit_label != "strong"
    assert result.eligibility != "FAIL"  # no years on the CV is an open question, not a no


def test_stated_five_years_with_a_short_cv_is_never_shown_strong():
    result = score_many(_profile(years=0.5, level=1), [_posting(years=5)], REFERENCE_NOW)[0]
    assert _shown_label(result) != "strong"


# ------------------------------------------------------------------ (b) soft skills are never gaps
def test_a_posting_with_only_soft_must_haves_has_no_gaps():
    """test_scoring_realism checks coverage is unknown here; this checks nothing is listed as missing."""
    soft = ["communication", "teamwork", "problem solving", "leadership", "attention to detail"]
    posting = _posting(must=soft)
    profile = _profile(years=3, skills=["python"])
    result = score_many(profile, [posting], REFERENCE_NOW)[0]
    assert result.missing_skills == []
    assert skill_gaps(profile, [posting]) == []


# ------------------------------------------------------------------ (c) old but open
@pytest.mark.parametrize("days", [31, 60, 120, 365])
def test_old_open_posting_is_shown_and_ranked_below_its_fresh_twin(days):
    """Any age, not only 90 days: never blocked, never demoted a label, always just below the fresh twin."""
    fresh = _posting(pid=1)
    old = _posting(pid=2, published_at=REFERENCE_NOW - timedelta(days=days))
    r_fresh, r_old = score_many(_profile(years=3), [fresh, old], REFERENCE_NOW)
    assert r_old.eligibility != "FAIL"
    assert r_old.fit_label == r_fresh.fit_label
    assert r_old.fit < r_fresh.fit


# ------------------------------------------------------------------ (d) full match beats half match
def test_full_skill_match_outranks_half_match_at_the_same_gates():
    profile = _profile(years=3, skills=["python", "sql", "react", "docker"])
    full = _posting(pid=1, must=["python", "sql", "react", "docker"])
    half = _posting(pid=2, must=["python", "sql", "java", "kubernetes"])
    r_full, r_half = score_many(profile, [full, half], REFERENCE_NOW)
    assert [g.status for g in r_full.gates] == [g.status for g in r_half.gates]
    assert r_full.fit > r_half.fit
    order = ["weak", "possible", "strong"]
    assert order.index(r_full.fit_label) >= order.index(r_half.fit_label)


# ------------------------------------------------------------------ (e) skill level matters for the fit
def test_basic_level_skills_give_a_lower_fit_than_advanced():
    """test_scoring_realism checks must-have coverage; this checks the fit the feed ranks by."""
    posting = _posting()
    basic = score_many(_profile(years=3, level=1), [posting], REFERENCE_NOW)[0]
    advanced = score_many(_profile(years=3, level=3), [posting], REFERENCE_NOW)[0]
    assert basic.fit < advanced.fit


# ------------------------------------------------------------------ (f) unknown is never a silent FAIL
def test_many_unknown_gates_stay_unknown_and_are_explained():
    """No education, language, licence, authorization or years on the CV, and no posting date."""
    reqs = Requirements(must_skills=SKILLS, education_min="bachelor", years_experience_min=3,
                        languages_required=["french"], licences_required=["P.Eng"],
                        work_authorization_text="Must be legally authorized to work in Canada")
    posting = _posting(requirements=reqs, published_at=None)
    gates = evaluate_gates(_profile(years=None), posting, REFERENCE_NOW)
    unknown = [g for g in gates if g.status == "UNKNOWN"]
    assert len(unknown) >= 3, [g.name for g in gates]
    assert not [g.name for g in gates if g.status == "FAIL"]
    assert all(g.reason.strip() for g in unknown)
    result = score_many(_profile(years=None), [posting], REFERENCE_NOW)[0]
    assert result.eligibility == "UNKNOWN"
    # At least one open question is said out loud in the reasons (reasons may be shortened with "…").
    assert any(g.reason.startswith(r.text.rstrip("…")) for r in result.reasons for g in unknown)
