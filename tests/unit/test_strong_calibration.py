"""Strong needs proof on skills: a job from another field is never "strong" because of location, degree and pay.

Reproduces the walkthrough bug where a Junior Data Analyst posting was labelled strong for a mechanical
engineer. The fit renormalizes over the categories it knows, so when the posting lists no hard skills the
skills category (40% of the weight) drops out and location, experience, education and preferences alone
reach 0.90. All profiles and postings here are synthetic.
"""

from datetime import timedelta

import pytest

from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.score import DEFAULT_THRESHOLDS, NO_SKILL_EVIDENCE_FIT_CAP, fit_label, score_many


def _mechanical_engineer() -> ProfileView:
    skills = [("solidworks", 3), ("autocad", 3), ("gd&t", 2), ("fea", 2), ("matlab", 2), ("python", 1),
              ("excel", 2)]
    facts = [FactView(id=i, kind="skill", value=s, level=lvl) for i, (s, lvl) in enumerate(skills, start=1)]
    facts += [FactView(id=50, kind="experience", value="Mechanical design engineer", years=5),
              FactView(id=51, kind="education", value="bachelor"),
              FactView(id=52, kind="domain", value="manufacturing")]
    return ProfileView(user_id=2, facts=facts, locations=["Toronto, ON"], work_modes=["onsite", "hybrid"],
                       target_titles=["Mechanical Engineer", "CAD Designer"], education_level="bachelor",
                       min_salary_cad=60000)


def _data_analyst() -> ProfileView:
    facts = [FactView(id=i, kind="skill", value=s, level=3) for i, s in enumerate(["sql", "excel", "tableau"], 1)]
    facts.append(FactView(id=50, kind="experience", value="Data analyst", years=2))
    return ProfileView(user_id=1, facts=facts, locations=["Toronto, ON"], work_modes=["hybrid"],
                       target_titles=["Data Analyst"], education_level="bachelor", min_salary_cad=60000)


def _junior_data_analyst(must=(), nice=()) -> PostingView:
    return PostingView(id=1, title="Junior Data Analyst", company="Example", city="Toronto", province="ON",
                       country="CA", location_text="Toronto, ON", work_mode="hybrid",
                       published_at=REFERENCE_NOW - timedelta(days=2), status="active", salary_max=70000,
                       salary_unit="year",
                       requirements=Requirements(must_skills=list(must), nice_skills=list(nice)))


def _label(profile: ProfileView, posting: PostingView) -> str:
    return score_many(profile, [posting], REFERENCE_NOW, active="weighted")[0].fit_label


@pytest.mark.parametrize("must", [[], ["communication", "teamwork"]], ids=["no-skills-listed", "soft-skills-only"])
def test_cross_domain_posting_without_hard_skills_is_not_strong(must):
    """The real-run shape of the bug: nothing to check on skills, yet fit 0.90 from location/degree/pay."""
    assert _label(_mechanical_engineer(), _junior_data_analyst(must)) != "strong"


def test_cross_domain_posting_with_one_shared_tool_is_not_strong():
    """Sharing Excel with a data job (1 of 3 must-haves) is not a strong match."""
    assert _label(_mechanical_engineer(), _junior_data_analyst(["sql", "excel", "tableau"])) != "strong"


def test_same_job_is_still_strong_for_a_data_analyst():
    """The rule must not empty the Strong label: a full skill match on the same posting stays strong."""
    assert _label(_data_analyst(), _junior_data_analyst(["sql", "excel", "tableau"])) == "strong"


def test_nice_to_haves_stand_in_when_no_must_haves_are_listed():
    """No must-haves but nice-to-haves: those are the skill evidence (all held = strong, none held = not)."""
    posting = _junior_data_analyst(nice=["sql", "tableau"])
    assert _label(_data_analyst(), posting) == "strong"
    assert _label(_mechanical_engineer(), posting) != "strong"


def test_two_of_three_must_haves_is_possible_not_strong():
    """Strong skill floor 0.70: with three must-haves, strong needs all three (the sweep's two wrong strongs)."""
    th = DEFAULT_THRESHOLDS
    assert fit_label(0.9, 2 / 3, th) == "possible"
    assert fit_label(0.9, 1.0, th) == "strong"


def test_unknown_skills_can_still_be_possible():
    """The rule only takes away strong: a posting with no listed skills is still shown as possible."""
    th = DEFAULT_THRESHOLDS
    assert fit_label(0.9, None, th) == "possible"
    assert fit_label(0.9, None, th, nice=0.8) == "strong"


# ------------------------------------------------------------------ phrase-style must-haves (non-tech postings)
def _nurse() -> ProfileView:
    facts = [FactView(id=1, kind="skill", value="patient assessment", level=3),
             FactView(id=2, kind="skill", value="medication administration", level=2),
             FactView(id=3, kind="licence", value="Registered Nurse (Ontario)")]
    return ProfileView(user_id=3, facts=facts)


def test_a_phrase_must_have_counts_when_half_its_words_are_in_the_profile():
    from ml.scorers import must_coverage

    posting = _junior_data_analyst(["comprehensive patient assessment", "safe medication administration"])
    assert must_coverage(_nurse(), posting) == pytest.approx((1.0 + 0.75) / 2)  # weakest matched word's level


def test_a_phrase_from_another_field_does_not_count():
    from ml.scorers import must_coverage

    assert must_coverage(_nurse(), _junior_data_analyst(["sql", "dashboard reporting"])) == 0.0


# ------------------------------------------------------------------ no must-haves = low evidence
@pytest.mark.parametrize("must", [[], ["communication", "teamwork"]], ids=["no-skills-listed", "soft-skills-only"])
def test_fit_number_reflects_low_evidence_when_no_hard_skills_are_listed(must):
    """Real run: 37 of 64 postings with no must-haves showed fit >= 0.70 from location, degree and pay alone."""
    result = score_many(_mechanical_engineer(), [_junior_data_analyst(must)], REFERENCE_NOW, active="weighted")[0]
    assert result.fit <= NO_SKILL_EVIDENCE_FIT_CAP < DEFAULT_THRESHOLDS["strong"]
    first = result.reasons[0]
    assert first.kind == "open" and "skills" in first.text.lower() and len(result.reasons) == 3


def test_fit_is_not_capped_when_must_haves_were_found():
    result = score_many(_data_analyst(), [_junior_data_analyst(["sql", "excel", "tableau"])], REFERENCE_NOW,
                        active="weighted")[0]
    assert result.fit > NO_SKILL_EVIDENCE_FIT_CAP and all(r.kind != "open" or "skills" not in r.text.lower()
                                                          for r in result.reasons)


def _with_requirements(must) -> PostingView:
    return _junior_data_analyst(must)


def test_posting_without_requirements_is_flagged_as_no_evidence():
    """No must-haves and no nice-to-haves: the match says there was nothing to check (skill_evidence False)."""
    none, some = score_many(_data_analyst(), [_with_requirements([]), _with_requirements(["sql", "excel"]).model_copy(
        update={"id": 2})], REFERENCE_NOW, active="weighted")
    assert none.skill_evidence is False
    assert some.skill_evidence is True
    assert none.fit <= NO_SKILL_EVIDENCE_FIT_CAP


def test_strong_needs_at_least_two_matched_must_haves():
    """"1 of 1: python" is 100% coverage on one word: Possible at most. Two of two is still Strong."""
    th = DEFAULT_THRESHOLDS
    assert fit_label(0.9, 1.0, th, n_have=1) == "possible"
    assert fit_label(0.9, 1.0, th, n_have=2) == "strong"
    assert fit_label(0.9, 1.0, th) == "strong", "callers that pass no count are unchanged"


def test_one_must_have_posting_scores_possible_not_strong():
    ana = _data_analyst()
    one, two = score_many(ana, [_junior_data_analyst(["sql"]), _junior_data_analyst(["sql", "excel"]).model_copy(
        update={"id": 2})], REFERENCE_NOW, active="weighted")
    assert one.fit_label != "strong"
    assert two.fit_label == "strong"
