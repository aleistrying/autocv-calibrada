"""QA review of Dec 7: licences, education levels and language names that should have matched and did not."""

import pytest

from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import gate_education, gate_language, gate_licence
from ml.qualifications import education_rank, licences_match, normalize_education, normalize_language


def _profile(kind, values, levels=None):
    levels = levels or [None] * len(values)
    return ProfileView(user_id=1, facts=[FactView(id=i, kind=kind, value=v, level=lv)
                                         for i, (v, lv) in enumerate(zip(values, levels, strict=True), 1)])


def _posting(**requirements):
    return PostingView(id=1, title="Example Job", company="Example Co", requirements=Requirements(**requirements))


@pytest.mark.parametrize(
    "required, held, expected",
    [
        ("RN", "Registered Nurse (RN)", True),
        ("P. Eng", "P.Eng.", True),
        ("P.Eng", "P. Eng.", True),
        ("Professional Engineer", "P.Eng. (Ontario)", True),
        ("CPA", "CPA, CMA", True),
        ("RN", "CNO RN", True),  # a CNO-registered RN is an RN
        # Still no match: a different licence, a narrower one, or one not held now.
        ("CNO RN", "RN", False),
        ("RN", "RPN", False),
        ("RN", "Registered Practical Nurse (RPN)", False),
        ("CPA", "CPA Candidate", False),
        ("RN", "Former Registered Nurse (RN)", False),
        ("RN", "RN (expired 2019)", False),
        ("309A", "442A", False),
    ],
)
def test_licence_matches_across_punctuation_and_inside_a_held_name(required, held, expected):
    assert licences_match(required, held) == expected


def test_licence_gate_passes_an_abbreviation_held_inside_a_longer_name():
    gate = gate_licence(_profile("licence", ["Registered Nurse (RN)"]), _posting(licences_required=["RN"]))
    assert gate.status == "PASS"
    gate = gate_licence(_profile("licence", ["P.Eng."]), _posting(licences_required=["P. Eng"]))
    assert gate.status == "PASS"


@pytest.mark.parametrize(
    "value, expected, rank",
    [
        ("High school", "none", 0),
        ("High school diploma", "none", 0),  # not a college diploma
        ("Secondary school diploma", "none", 0),
        ("Diploma in IT", "diploma", 1),
        ("College diploma in Business", "diploma", 1),
        ("Bachelor's in Nursing", "bachelor", 2),
        ("Master of Data Science", "master", 3),
        ("PhD in Physics", "phd", 4),
        ("Bachelor of Science and Master of Science", None, None),  # two levels: ml/gates.py reads both
        ("Mastery of Excel", None, None),
    ],
)
def test_education_levels_with_a_field_and_high_school(value, expected, rank):
    assert normalize_education(value) == expected
    assert education_rank(value) == rank


def test_high_school_diploma_does_not_pass_a_college_diploma_requirement():
    posting = _posting(education_min="diploma", evidence={"education_min": "College diploma required."})
    assert gate_education(_profile("education", ["High school diploma"]), posting).status == "FAIL"
    assert gate_education(_profile("education", ["Diploma in IT"]), posting).status == "PASS"


@pytest.mark.parametrize(
    "value, expected",
    [("Français", "french"), ("francais", "french"), ("French", "french"), ("Español", "spanish"),
     ("Deutsch", "german"), ("中文", "chinese"), ("Tagalog", "filipino"), (" English ", "english")],
)
def test_language_endonyms(value, expected):
    assert normalize_language(value) == expected


def test_language_gate_reads_francais_as_french():
    posting = _posting(languages_required=["French"])
    assert gate_language(_profile("language", ["Français"], [3]), posting).status == "PASS"
    assert gate_language(_profile("language", ["Français"], [1]), posting).status == "FAIL"
    assert gate_language(_profile("language", ["Español"], [3]), _posting(languages_required=["spanish"])).status \
        == "PASS"
