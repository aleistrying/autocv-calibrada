"""The term/program gate: co-op and intern postings that need a specific term, work-term length, returning
student status or enrolment in a named program are checked against the profile. A mismatch or an unknown is
flagged (UNKNOWN, shown as an open question) and never silently dropped; a posting without such a requirement
passes."""

from datetime import UTC, datetime

import pytest

from ml.contracts import GATE_NAMES, OPTIONAL_GATE_NAMES, PostingView, ProfileView
from ml.gates import evaluate_gates, gate_term

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def _posting(description: str, title: str = "Software Engineering Co-op") -> PostingView:
    return PostingView(id=1, title=title, company="Acme", description=description)


def test_term_gate_only_appears_where_it_applies():
    plain = evaluate_gates(ProfileView(user_id=1), _posting("Build things."), NOW)
    assert [g.name for g in plain] == list(GATE_NAMES)  # the nine usual gates, no term gate
    coop = evaluate_gates(ProfileView(user_id=1), _posting("A Summer 2027 co-op."), NOW)
    assert {g.name for g in coop} == set(GATE_NAMES) | set(OPTIONAL_GATE_NAMES)


def test_no_term_requirement_gives_no_gate():
    assert gate_term(ProfileView(user_id=1), _posting("Build dashboards with SQL.")) is None


def test_specific_term_with_unknown_profile_is_flagged_not_dropped():
    gate = gate_term(ProfileView(user_id=1), _posting("This is a Summer 2027 co-op placement."))
    assert gate.status == "UNKNOWN" and "Summer 2027" in gate.reason


def test_specific_term_matching_the_profile_passes():
    profile = ProfileView(user_id=1, available_terms=["Summer 2027"])
    assert gate_term(profile, _posting("Co-op term: Summer 2027.")).status == "PASS"


def test_specific_term_not_available_is_flagged():
    profile = ProfileView(user_id=1, available_terms=["Winter 2027"])
    gate = gate_term(profile, _posting("Internship starting Summer 2027 (May to August)."))
    assert gate.status == "UNKNOWN" and "Summer 2027" in gate.reason and "Winter 2027" in gate.reason


def test_any_of_several_listed_terms_is_enough():
    profile = ProfileView(user_id=1, available_terms=["Winter 2027"])
    assert gate_term(profile, _posting("Co-op for Winter 2027 or Summer 2027.")).status == "PASS"


def test_a_year_alone_is_not_a_term_on_a_non_coop_posting():
    posting = _posting("Applications close Summer 2027.", title="Senior Accountant")
    assert gate_term(ProfileView(user_id=1), posting) is None


@pytest.mark.parametrize("text", ["This is an 8-month co-op.", "8 month work term", "A 12-16 month internship."])
def test_work_term_length_is_checked(text):
    assert gate_term(ProfileView(user_id=1), _posting(text)).status == "UNKNOWN"
    eight = _posting("This is an 8-month co-op.")
    assert gate_term(ProfileView(user_id=1, available_months=8), eight).status == "PASS"
    assert gate_term(ProfileView(user_id=1, available_months=4), eight).status == "UNKNOWN"


def test_must_be_returning_to_studies():
    posting = _posting("Candidates must be returning to studies after the work term.")
    assert gate_term(ProfileView(user_id=1), posting).status == "UNKNOWN"
    assert gate_term(ProfileView(user_id=1, returning_to_studies=True), posting).status == "PASS"
    gate = gate_term(ProfileView(user_id=1, returning_to_studies=False), posting)
    assert gate.status == "UNKNOWN" and "returning" in gate.reason


def test_enrolment_in_a_named_program():
    posting = _posting("You must be enrolled in the Computer Science program at an accredited university.")
    assert gate_term(ProfileView(user_id=1), posting).status == "UNKNOWN"
    assert gate_term(ProfileView(user_id=1, program="BSc Computer Science"), posting).status == "PASS"
    assert gate_term(ProfileView(user_id=1, program="Graduate Certificate in AI"), posting).status == "UNKNOWN"


def test_months_not_tied_to_the_term_are_ignored():
    posting = _posting("Co-op student. 6 months of experience helps; apply within 12 months of graduating.")
    assert gate_term(ProfileView(user_id=1), posting) is None
    assert gate_term(ProfileView(user_id=1), _posting("The work term is 4 months long.")).status == "UNKNOWN"
