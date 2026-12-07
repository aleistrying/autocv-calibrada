"""Place names in the location gate: accents, dots, apostrophes and a province code written without a comma don't
change which city or province it is. Synthetic data only.

Found in the backend review of Dec 7: a user whose required city was "Montreal" had every "Montréal" job blocked,
and "Québec" or "Newfoundland and Labrador" in relocate_to matched nothing.
"""

import pytest

from ingest.contracts import Requirements
from ml.contracts import PostingView, ProfileView
from ml.gates import gate_location


def _profile(locations=("Toronto, ON",), relocate_to=()):
    return ProfileView(user_id=1, locations=list(locations), hard_constraints=["location"],
                       relocate_to=list(relocate_to))


def _posting(city, province=None, mode="onsite", text=None):
    return PostingView(id=1, title="Data Analyst", company="Example", city=city, province=province, country="CA",
                       work_mode=mode, location_text=text, requirements=Requirements())


@pytest.mark.parametrize("wanted,city,province", [
    ("Montreal", "Montréal", "QC"),
    ("Montréal, QC", "Montreal", "QC"),
    ("St Johns", "St. John's", "NL"),
    ("st. john’s", "St. John's", "NL"),
    ("Calgary AB", "Calgary", "AB"),
    ("TORONTO", "Toronto", "ON"),
])
def test_required_city_matches_the_same_city_written_differently(wanted, city, province):
    gate = gate_location(_profile(locations=[wanted]), _posting(city, province))
    assert gate.status == "PASS", gate.reason


@pytest.mark.parametrize("entry,city,province", [
    ("Québec", "Quebec City", "QC"),
    ("Quebec", "Montréal", None),          # province from the city, accented
    ("Newfoundland and Labrador", "St. John's", "NL"),
    ("PEI", "Charlottetown", "PE"),
    ("Calgary AB", "Calgary", "AB"),
])
def test_relocation_entry_matches_however_the_place_is_written(entry, city, province):
    gate = gate_location(_profile(relocate_to=[entry]), _posting(city, province))
    assert gate.status == "PASS", gate.reason


def test_remote_job_limited_to_an_accented_city_names_the_users_city():
    gate = gate_location(_profile(locations=["Montreal"]), _posting(None, mode="remote", text="Remote - Montréal"))
    assert gate.status == "PASS" and "Montreal" in gate.reason


@pytest.mark.parametrize("wanted,city,province", [
    ("London, ON", "Londonderry", "NS"),   # a prefix is not the same city
    ("Victoria", "Victoriaville", "QC"),
    ("Quebec", "Toronto", "ON"),           # a different province still fails (relocate entry below)
])
def test_different_places_still_fail(wanted, city, province):
    gate = gate_location(_profile(locations=[wanted]), _posting(city, province))
    assert gate.status == "FAIL"
