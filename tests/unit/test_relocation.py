"""Relocation preference (preferences.open_to_relocate / relocate_to) in the location gate. Synthetic data only.

A Toronto user with "location" as a hard constraint: a Mississauga onsite job is blocked unless they would move.
"""

import pytest

from ingest.contracts import Requirements
from ml.contracts import Gate, PostingView, ProfileView
from ml.gates import RELOCATE_MISS, gate_location, is_soft_miss
from ml.score import build_reasons, gate_reason_kind
from ml.scorers import WeightedScorer


def _profile(hard=True, open_to_relocate=False, relocate_to=()):
    return ProfileView(user_id=1, locations=["Toronto, ON"], hard_constraints=["location"] if hard else [],
                       open_to_relocate=open_to_relocate, relocate_to=list(relocate_to))


def _posting(city="Mississauga", province="ON", mode="onsite", text=None, country="CA"):
    return PostingView(id=1, title="Data Analyst", company="Example", city=city, province=province, country=country,
                       work_mode=mode, location_text=text or (f"{city}, {province}" if city else province),
                       requirements=Requirements())


def test_defaults_are_off():
    p = ProfileView(user_id=1)
    assert p.open_to_relocate is False and p.relocate_to == []


def test_hard_constraint_still_blocks_without_relocation():
    gate = gate_location(_profile(), _posting())
    assert gate.status == "FAIL" and gate_reason_kind(gate) == "blocked"
    assert gate.reason == "In Mississauga; outside your required cities."


def test_soft_preference_without_relocation_is_unchanged():
    gate = gate_location(_profile(hard=False), _posting())
    assert gate.status == "PASS" and gate.reason == "In Mississauga, outside your preferred cities."
    assert gate_reason_kind(gate) == "lower"


def test_relocate_to_city_passes_like_one_of_your_cities():
    gate = gate_location(_profile(open_to_relocate=True, relocate_to=["Calgary, AB"]),
                         _posting("Calgary", "AB", text="Calgary, AB"))
    assert gate.status == "PASS" and gate.reason == "In Calgary, where you'd move."
    assert not is_soft_miss(gate) and gate_reason_kind(gate) == "ok"


@pytest.mark.parametrize("entry", ["AB", "ab", "Alberta", "Canada"])
def test_relocate_to_province_or_canada_matches_every_city_in_it(entry):
    gate = gate_location(_profile(relocate_to=[entry]), _posting("Edmonton", "AB"))
    assert gate.status == "PASS" and gate.reason == "In Edmonton, where you'd move."


def test_relocate_to_province_uses_the_city_when_the_posting_has_no_province():
    gate = gate_location(_profile(relocate_to=["BC"]), _posting("Vancouver", None, text="Vancouver"))
    assert gate.status == "PASS" and gate_reason_kind(gate) == "ok"


def test_relocate_to_province_matches_a_posting_with_only_a_province():
    gate = gate_location(_profile(relocate_to=["ON"]), _posting(None, "ON", text="Ontario"))
    assert gate.status == "PASS" and gate.reason == "In Ontario, where you'd move."


def test_relocate_to_elsewhere_keeps_the_hard_block():
    gate = gate_location(_profile(open_to_relocate=True, relocate_to=["Calgary, AB"]), _posting())
    assert gate.status == "FAIL"


def test_relocate_to_elsewhere_keeps_the_soft_miss():
    gate = gate_location(_profile(hard=False, open_to_relocate=True, relocate_to=["BC"]), _posting())
    assert gate.status == "PASS" and gate_reason_kind(gate) == "lower"
    assert gate.reason.endswith("outside your preferred cities.")


def test_open_anywhere_passes_every_canadian_city_lower():
    gate = gate_location(_profile(open_to_relocate=True), _posting())
    assert gate.status == "PASS" and gate.reason == RELOCATE_MISS
    assert gate.reason == "Outside your cities; you're open to moving."
    assert is_soft_miss(gate) and gate_reason_kind(gate) == "lower"


def test_open_anywhere_also_covers_a_posting_without_a_city():
    gate = gate_location(_profile(open_to_relocate=True), _posting(None, None, text="Canada"))
    assert gate.status == "PASS" and gate_reason_kind(gate) == "lower"


def test_open_anywhere_never_opens_jobs_outside_canada():
    gate = gate_location(_profile(open_to_relocate=True, relocate_to=[]),
                         _posting("New York", None, text="New York, USA", country="OTHER"))
    assert gate.status == "FAIL" and gate.reason == "This job is outside Canada."


def test_own_city_still_wins_over_relocation():
    gate = gate_location(_profile(open_to_relocate=True), _posting("Toronto", "ON"))
    assert gate.reason == "In Toronto, one of your cities." and gate_reason_kind(gate) == "ok"


@pytest.mark.parametrize("relocation", [{}, {"open_to_relocate": True}, {"relocate_to": ["BC"]}])
@pytest.mark.parametrize("text, expected", [("Remote (Canada)", "PASS"), ("Remote", "UNKNOWN")])
def test_remote_jobs_are_unchanged(relocation, text, expected):
    gate = gate_location(_profile(**relocation), _posting(None, None, mode="remote", text=text))
    assert gate.status == expected


def test_reason_kinds_reach_the_match_reasons():
    profile = _profile(open_to_relocate=True)
    posting = _posting()
    gates = [gate_location(profile, posting)]
    gates += [Gate(name=n, status="PASS", reason=f"{n} ok") for n in ("work_mode", "education", "language")]
    reasons = build_reasons(profile, posting, gates)
    moving = next(r for r in reasons if r.text == RELOCATE_MISS)
    assert moving.kind == "lower" and moving.source == "preference"


def test_a_place_you_would_move_to_counts_as_in_city_for_the_location_score():
    posting = _posting("Calgary", "AB", text="Calgary, AB")
    moving = _profile(relocate_to=["Calgary, AB"])
    anywhere = _profile(hard=False, open_to_relocate=True)
    scorer = WeightedScorer()
    near = scorer.breakdown(moving, posting, None)[2]["location"]
    far = scorer.breakdown(anywhere, posting, None)[2]["location"]
    assert near > far
