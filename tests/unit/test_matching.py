"""Gates, scorers and cross-profession regressions on the fixtures (no database)."""

from datetime import timedelta

import pytest

from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW, fixture_postings, posting_views, profile_view
from ml.gates import eligibility, evaluate_gates
from ml.score import gate_reason_kind, score_many
from ml.scorers import BASE_SCORER_NAMES


def _posting(**kw) -> PostingView:
    base = dict(id=1, title="Data Analyst", company="Example", city="Ottawa", province="ON", country="CA",
                work_mode="hybrid", published_at=REFERENCE_NOW - timedelta(days=2), status="active")
    base.update(kw)
    return PostingView(**base)


def _gate(gates, name):
    return next(g for g in gates if g.name == name)


def test_unknown_is_not_fail():
    profile = ProfileView(user_id=1, facts=[FactView(id=1, kind="skill", value="sql")], locations=["Ottawa, ON"],
                          work_modes=["hybrid"])  # no education, no licence facts
    posting = _posting(requirements=Requirements(must_skills=["sql"], education_min="bachelor",
                                                 licences_required=["CPA"]))
    gates = evaluate_gates(profile, posting, REFERENCE_NOW)
    assert _gate(gates, "education").status == "UNKNOWN"
    assert _gate(gates, "licence").status == "UNKNOWN"
    assert eligibility(gates) == "UNKNOWN"  # never FAIL because of missing information
    result = score_many(profile, [posting], REFERENCE_NOW)[0]
    assert result.eligibility == "UNKNOWN" and result.fit_label in ("strong", "possible")


def test_french_preferred_is_not_a_gate_but_required_is():
    ana = profile_view("ana")  # French level 1 (basic)
    preferred = _posting(requirements=Requirements(languages_preferred=["french"]))
    required = _posting(requirements=Requirements(languages_required=["english", "french"]))
    assert _gate(evaluate_gates(ana, preferred, REFERENCE_NOW), "language").status == "PASS"
    assert _gate(evaluate_gates(ana, required, REFERENCE_NOW), "language").status == "FAIL"


def test_remote_in_canada_counts_for_any_city_even_with_hard_location():
    ben = profile_view("ben")  # Toronto/Mississauga, location is a hard constraint
    remote = _posting(city=None, province=None, work_mode="remote", location_text="Remote (Canada)")
    ottawa = _posting(work_mode="onsite")
    assert _gate(evaluate_gates(ben, remote, REFERENCE_NOW), "location").status == "PASS"
    assert _gate(evaluate_gates(ben, ottawa, REFERENCE_NOW), "location").status == "FAIL"


def test_closed_and_old_postings_fail_status_and_window():
    ana = profile_view("ana")
    gates = evaluate_gates(ana, _posting(status="gone", published_at=REFERENCE_NOW - timedelta(days=60)),
                           REFERENCE_NOW)
    assert _gate(gates, "status").status == "FAIL" and _gate(gates, "posted_window").status == "FAIL"


@pytest.mark.parametrize("user", ["ana", "ben"])
def test_every_scorer_returns_a_value_in_range(user):
    results = score_many(profile_view(user), posting_views(), REFERENCE_NOW)
    for r in results:
        names = {s.name for s in r.scorers}
        assert set(BASE_SCORER_NAMES) <= names
        assert all(0.0 <= s.value <= 1.0 for s in r.scorers), r.scorers
        assert 0.0 <= r.fit <= 1.0 and 0.0 <= r.coverage <= 1.0
        assert len(r.reasons) == 3 and all(len(x.text) <= 90 for x in r.reasons)
        assert len(r.explanations) == 3


def _professions(user: str, labels: set[str]) -> dict[str, list[str]]:
    views = posting_views()
    prof = {i: p["profession"] for i, p in enumerate(fixture_postings(), start=1)}
    out: dict[str, list[str]] = {}
    for v, r in zip(views, score_many(profile_view(user), views, REFERENCE_NOW), strict=True):
        if r.fit_label in labels and r.eligibility != "FAIL":
            out.setdefault(prof[v.id], []).append(v.title)
    return out


def test_cross_profession_ben_gets_no_strong_software_job():
    strong = _professions("ben", {"strong"})
    assert "software" not in strong and "data" not in strong
    assert "mechanical" in strong  # and he does get his own profession


def test_cross_profession_ana_gets_no_nursing_job():
    shown = _professions("ana", {"strong", "possible"})
    assert "nursing" not in shown
    assert "data" in _professions("ana", {"strong"})


def test_every_reason_carries_its_kind():
    """The matcher sets Reason.kind, so the UI never guesses ok/lower/open/blocked from the words."""
    for user in ("ana", "ben"):
        for r in score_many(profile_view(user), posting_views(), REFERENCE_NOW):
            for reason in r.reasons:
                assert reason.kind in ("ok", "lower", "open", "blocked"), reason
                failed = {g.reason for g in r.gates if g.status == "FAIL"}
                if reason.text in failed:
                    assert reason.kind == "blocked"


def test_soft_preference_misses_are_lower_and_hard_misses_blocked():
    soft = ProfileView(user_id=1, facts=[FactView(id=1, kind="skill", value="sql")], locations=["Toronto, ON"],
                       work_modes=["hybrid"])
    posting = _posting(city="Windsor", work_mode="onsite", requirements=Requirements(must_skills=["sql"]))
    kinds = {r.text: r.kind for r in score_many(soft, [posting], REFERENCE_NOW)[0].reasons}
    assert kinds["In Windsor, outside your preferred cities."] == "lower"
    mode = _gate(evaluate_gates(soft, posting, REFERENCE_NOW), "work_mode")
    assert mode.reason == "Onsite; you prefer hybrid." and gate_reason_kind(mode) == "lower"
    hard = soft.model_copy(update={"hard_constraints": ["location", "work_mode"]})
    hard_kinds = {r.text: r.kind for r in score_many(hard, [posting], REFERENCE_NOW)[0].reasons}
    assert hard_kinds["In Windsor; outside your required cities."] == "blocked"
    assert hard_kinds["Onsite; you prefer hybrid."] == "blocked"


def test_unknown_reason_is_open_and_skills_reason_is_ok():
    profile = ProfileView(user_id=1, facts=[FactView(id=1, kind="skill", value="sql")], locations=["Ottawa, ON"],
                          work_modes=["hybrid"])
    posting = _posting(requirements=Requirements(must_skills=["sql"], licences_required=["CPA"]))
    reasons = score_many(profile, [posting], REFERENCE_NOW)[0].reasons
    assert reasons[0].text.startswith("You have 1 of 1") and reasons[0].kind == "ok"
    assert any(r.text.startswith("Needs your answer") and r.kind == "open" for r in reasons)
