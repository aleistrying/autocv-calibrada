"""Direction fit (#39): the target titles and the level they name steer the ranking, never a gate.

Rules under test (ml/direction.py):
- no target titles: nothing changes, the fit is the plain weighted fit;
- direction = 0.6 x best title similarity + 0.4 x level match (when the targets name a level);
- fit = w x skill fit + (1 - w) x direction, with w = 0.8 / 0.6 / 0.4 for skills / mix (the default) / direction;
- a job two levels above the level the targets name (senior, for an intern) can't be Strong;
- a job whose title is unlike every target title (sales, executive assistant) can't be Strong.
Synthetic profiles and postings only.
"""

from datetime import UTC, datetime

import pytest

from ingest.contracts import Requirements
from ml import direction
from ml.contracts import FactView, PostingView, ProfileView
from ml.score import score_many
from ml.scorers import WeightedScorer

NOW = datetime(2026, 12, 6, tzinfo=UTC)
TARGETS = ["Machine Learning Intern", "Data Science Intern", "AI Co-op", "Machine Learning Engineer"]
SKILLS = ["python", "pytorch", "sql"]


def profile(titles=(), focus=None, skills=SKILLS) -> ProfileView:
    facts = [FactView(id=i + 1, kind="skill", value=s, level=3) for i, s in enumerate(skills)]
    facts.append(FactView(id=50, kind="experience", value="Professional experience", years=5.0))
    facts.append(FactView(id=51, kind="education", value="bachelor", evidence_quote="BSc Computer Science, 2019"))
    return ProfileView(user_id=1, facts=facts, target_titles=list(titles), fit_focus=focus)


def posting(title: str, pid: int = 1, must=SKILLS) -> PostingView:
    return PostingView(id=pid, title=title, company="Example Co", city="Toronto", province="ON", country="CA",
                       location_text="Toronto, ON", work_mode="hybrid", published_at=NOW,
                       requirements=Requirements(must_skills=list(must)))


# ------------------------------------------------------------------ levels
def test_target_levels_come_from_the_level_words_in_the_target_titles():
    assert direction.target_levels(TARGETS) == {0}  # intern, co-op; "Machine Learning Engineer" names none
    assert direction.target_levels(["Senior Accountant", "Accountant"]) == {2}
    assert direction.target_levels(["Data Analyst"]) == set()


def test_a_title_without_a_level_word_counts_as_mid_level():
    assert direction.posting_level("Data Engineer") == 1
    assert direction.posting_level("Sr. Machine Learning Engineer") == 2
    assert direction.posting_level("Machine Learning Intern 2027") == 0


def test_level_match_is_one_half_or_zero_by_distance():
    assert direction.level_match({0}, "Machine Learning Intern") == 1.0
    assert direction.level_match({0}, "Data Engineer") == 0.5
    assert direction.level_match({0}, "Senior Machine Learning Engineer") == 0.0
    assert direction.level_match(set(), "Senior Machine Learning Engineer") is None


# ------------------------------------------------------------------ direction fit
def test_no_target_titles_means_no_direction_and_an_unchanged_fit():
    p, job = profile(), posting("Senior Machine Learning Engineer")
    assert direction.direction_fit(p, job) is None
    value, _, cats = WeightedScorer(NOW).breakdown(p, job)
    known = {k: v for k, v in cats.items() if v is not None}
    from ml.scorers import WEIGHTS
    plain = sum(WEIGHTS[k] * v for k, v in known.items()) / sum(WEIGHTS[k] for k in known)
    assert value == pytest.approx(plain)


def test_on_target_internship_beats_senior_same_field_beats_off_target():
    p = profile(TARGETS)
    intern = direction.direction_fit(p, posting("Machine Learning Intern (Summer 2027)"))[0]
    senior = direction.direction_fit(p, posting("Senior Machine Learning Engineer"))[0]
    sales = direction.direction_fit(p, posting("Account Executive - Commercial"))[0]
    assert intern == pytest.approx(1.0)
    assert senior == pytest.approx(0.6)  # title matches, level two away
    assert sales == pytest.approx(0.2)  # no title word in common, no level word (mid: one away)
    assert intern > senior > sales


def test_skill_weight_follows_the_onboarding_choice_and_defaults_to_skills():
    assert direction.skill_weight(profile(TARGETS)) == 0.8  # no answer: skills (owner's decision, 2026-12-07)
    assert direction.skill_weight(profile(TARGETS, "mix")) == 0.6
    assert direction.skill_weight(profile(TARGETS, "skills")) == 0.8
    assert direction.skill_weight(profile(TARGETS, "direction")) == 0.4


def test_the_blend_is_w_skill_plus_one_minus_w_direction():
    p, job = profile(TARGETS, "direction"), posting("Senior Machine Learning Engineer")
    skill_only, _, _ = WeightedScorer(NOW).breakdown(profile(), job)  # same facts, no targets
    with_dir, _, _ = WeightedScorer(NOW).breakdown(p, job)
    skill_part = WeightedScorer(NOW).breakdown(p, job, with_direction=False)[0]
    assert with_dir == pytest.approx(0.4 * skill_part + 0.6 * 0.6)
    assert skill_only != with_dir


# ------------------------------------------------------------------ ranking and caps
def test_with_targets_the_internship_ranks_above_senior_and_off_target_roles():
    jobs = [posting("Senior Machine Learning Engineer", 1), posting("Executive Business Partner", 2, must=[]),
            posting("Machine Learning Intern (Summer 2027)", 3)]
    ranked = sorted(score_many(profile(TARGETS), jobs, now=NOW, active="weighted"), key=lambda r: -r.fit)
    assert [r.posting_id for r in ranked][0] == 3


def test_a_senior_role_is_not_strong_for_someone_looking_for_internships():
    res = score_many(profile(TARGETS), [posting("Senior Machine Learning Engineer")], now=NOW, active="weighted")[0]
    assert res.fit_label == "possible"
    assert any("level" in r.text.lower() for r in res.reasons)


def test_the_same_senior_role_can_be_strong_without_targets():
    res = score_many(profile(), [posting("Senior Machine Learning Engineer")], now=NOW, active="weighted")[0]
    assert res.fit_label == "strong"


def test_an_off_target_title_is_capped_and_says_why():
    assert "Not like your target titles" in direction.strong_cap_reason(profile(["Data Analyst"]),
                                                                       posting("Account Executive"))
    assert direction.strong_cap_reason(profile(["Data Analyst"]), posting("Senior Data Analyst")) is None
    assert direction.strong_cap_reason(profile(), posting("Account Executive")) is None  # no targets, no cap


def test_an_off_target_title_ranks_below_the_same_job_on_target_with_every_skill():
    p = profile(["Data Analyst"], "skills")
    sales, analyst = score_many(p, [posting("Account Executive", 1), posting("Data Analyst", 2)], now=NOW,
                                active="weighted")
    assert sales.fit_label == "possible" and analyst.fit_label == "strong"
    assert any("Not like your target titles" in r.text and r.kind == "lower" for r in sales.reasons)


def test_explanations_name_the_direction_part():
    res = score_many(profile(TARGETS), [posting("Machine Learning Intern")], now=NOW, active="weighted")[0]
    assert any(e.feature == "direction" for e in res.explanations)


# ------------------------------------------------------------------ a target's level word must fit too
def test_a_target_with_a_level_does_not_match_a_job_two_levels_away():
    """"AI Intern" must not match "Staff Fullstack Engineer, Okta Secures AI" through the word AI alone."""
    p = profile(TARGETS)
    title = direction.title_match(p, posting("Staff Fullstack Engineer, Okta Secures AI"))[0]
    assert title < 0.5
    staff_ai = direction.direction_fit(p, posting("Staff Fullstack Engineer, Okta Secures AI"))[0]
    ml_intern = direction.direction_fit(p, posting("Machine Learning Intern 2027"))[0]
    assert ml_intern > staff_ai


def test_a_target_without_a_level_still_matches_any_level():
    p = profile(TARGETS)  # "Machine Learning Engineer" names no level
    assert direction.title_match(p, posting("Senior Machine Learning Engineer"))[0] == 1.0


def test_with_only_levelled_targets_a_far_job_has_no_title_match():
    p = profile(["AI Intern"])
    value, text = direction.title_match(p, posting("Staff Security Engineer, Enterprise AI"))
    assert value == 0.0 and "unlike" in text


def test_staff_with_any_one_or_two_words_before_engineer_is_senior():
    assert direction.posting_level("Staff Fullstack Engineer, Okta Secures AI") == 2
    assert direction.posting_level("Staff FullStack Engineer, Secures AI") == 2
    assert direction.posting_level("Staff Accountant") == 1  # not an engineering ladder title


# ------------------------------------------------------------------ entry-only targets (follow-up to #194)
ENTRY_TARGETS = ["GenAi Intern", "AI/ML Intern", "ML Coop", "AI Coop"]


@pytest.mark.parametrize("title", ["Staff Machine Learning Product Engineer", "Intermediate Software Engineer",
                                   "Machine Learning Engineer II", "Senior Data Scientist", "Engineering Manager"])
def test_higher_level_titles_are_above_entry_only_targets(title):
    assert direction.above_target_level(profile(ENTRY_TARGETS), posting(title))


@pytest.mark.parametrize("title", ["Machine Learning Intern", "Data Scientist", "Forward Deployed Engineer"])
def test_entry_and_unlabeled_titles_are_not_above_entry_targets(title):
    assert not direction.above_target_level(profile(ENTRY_TARGETS), posting(title))


def test_no_flag_when_a_target_names_a_higher_level_or_none():
    assert not direction.above_target_level(profile(["Data Scientist"]), posting("Senior Data Scientist"))
    assert not direction.above_target_level(profile(), posting("Senior Data Scientist"))


def test_above_level_jobs_rank_after_entry_ones_and_are_not_strong():
    from ml.score import score_many
    p = profile(ENTRY_TARGETS, focus="mix")
    jobs = [posting("Staff Machine Learning Product Engineer", 1), posting("Machine Learning Engineer II", 2),
            posting("Machine Learning Intern", 3)]
    res = {r.posting_id: r for r in score_many(p, jobs, NOW, active="weighted")}
    assert res[1].above_target_level and res[2].above_target_level and not res[3].above_target_level
    assert res[1].fit_label != "strong" and res[2].fit_label != "strong"
