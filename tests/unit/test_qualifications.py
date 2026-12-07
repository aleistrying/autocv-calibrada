"""Unit tests for academic and professional qualifications."""

import pytest

from ml.qualifications import (
    education_rank,
    licences_match,
    normalize_education,
    normalize_licence,
)


# Validate the academic normalization
@pytest.mark.parametrize(
    "value, expected, rank",
    [
        ("Bachelor", "bachelor", 2),
        ("Bachelor's Degree", "bachelor", 2),
        ("Bachelor of Science", "bachelor", 2),
        ("B.Sc.", "bachelor", 2),
        ("B.Eng.", "bachelor", 2),
        ("BEng", "bachelor", 2),
        ("BASc", "bachelor", 2),
        ("Master of Science", "master", 3),
        ("M.Sc.", "master", 3),
        ("MBA", "master", 3),
        ("Ph.D.", "phd", 4),
        ("Doctor of Philosophy", "phd", 4),
        ("College Diploma", "diploma", 1),
        ("Advanced Diploma", "diploma", 1),
        ("Ontario College Graduate Certificate", None, None),
        ("Unknown qualification", None, None),
        ("", None, None),
        (None, None, None),
        ("none", "none", 0),
        ("  B.Eng.  ", "bachelor", 2),
        ("Bachelor’s Degree", "bachelor", 2),
        ("Master   of Science", "master", 3),
        ("No degree", "none", 0),
    ],
)
def test_normalize_education(value, expected, rank):
    assert normalize_education(value) == expected
    assert education_rank(value) == rank

# Validate the licenses normalization
@pytest.mark.parametrize(
    "value, expected",
    [
        ("P.Eng.", "peng"),
        ("Professional Engineer", "peng"),
        ("Professional Engineer Licence", "peng"),
        ("EIT", "eit"),
        ("Engineer-in-Training", "eit"),
        ("CPA", "cpa"),
        ("Chartered Professional Accountant", "cpa"),
        ("RN", "rn"),
        ("Registered Nurse", "rn"),
        ("RPN", "rpn"),
        ("CNO RN", "cno_rn"),
        ("CNO RPN", "cno_rpn"),
        ("OAA Intern", "oaa_intern"),
        ("LSO Lawyer Licence", "lso_lawyer"),
        ("LSO Paralegal Licence", "lso_paralegal"),
        ("LLQP", "llqp"),
        (
            "Ontario General Insurance Adjuster Licence",
            "ontario_general_insurance_adjuster",
        ),
        ("309A", "309a"),
        ("442A", "442a"),
        ("313A", "313a"),
        ("G2", "g2"),
        ("Gas Technician 2", "g2"),
        ("Unknown Licence", None),
        ("", None),
        (None, None),
        ("  P.Eng.  ", "peng"),
        ("professional   engineer", "peng"),
        ("OAA Architect", "oaa"),
        ("Registered Practical Nurse", "rpn"),
        ("cno_rn", "cno_rn"),
    ],
)
def test_normalize_licence(value, expected):
    assert normalize_licence(value) == expected

# Validate the equivalence of licenses
@pytest.mark.parametrize(
    "required, held, expected",
    [
        ("P.Eng.", "Professional Engineer", True),
        ("CPA", "Chartered Professional Accountant", True),
        ("EIT", "Engineer-in-Training", True),
        ("RN", "Registered Nurse", True),
        ("CNO RN", "CNO Registered Nurse", True),
        ("P.Eng.", "EIT", False),
        ("RN", "RPN", False),
        ("CNO RN", "RN", False),
        ("CNO RN", "CNO RPN", False),
        ("OAA Architect", "OAA Intern", False),
        ("LSO Lawyer", "LSO Paralegal", False),
        ("309A", "442A", False),
        ("313A", "313A Licence", True),
        ("G2", "Gas Technician 2", True),
        ("Unknown Licence", "Unknown Licence", True),
        ("Unknown Licence A", "Unknown Licence B", False),
        ("CPA", "", False),
        ("", "", False),
        ("", "CPA", False),
        ("  CPA  ", "cpa", True),
        ("Professional Engineer", "P.Eng.", True),
        ("P.Eng.", "Not a Professional Engineer", False),
        ("CPA", "CPA Candidate", False),
        ("RN", "Former Registered Nurse", False),
    ],
)
def test_licences_match(required, held, expected):
    assert licences_match(required, held) == expected

# Validate possible collisions between aliases
@pytest.mark.parametrize(
    "alias_group",
    [
        "EDUCATION_ALIASES",
        "LICENCE_ALIASES",
    ],
)
def test_qualification_aliases_have_no_collisions(alias_group):
    from ml import qualifications

    groups = getattr(qualifications, alias_group)
    seen = {}

    for canonical, aliases in groups.items():
        for alias in (canonical, *aliases):
            key = qualifications._normalize_qualification(alias)

            assert key not in seen or seen[key] == canonical, (
                f"Alias collision: {alias!r} maps to "
                f"{seen.get(key)!r} and {canonical!r}"
            )

            seen[key] = canonical

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("313A certificate", "313a"),
        ("CNO registration (RN)", "cno_rn"),
        ("CNO registration (RPN)", "cno_rpn"),
        ("G2 gas licence", "g2"),
        ("OAA intern registration", "oaa_intern"),
    ],
)
def test_fixture_licence_aliases(raw, expected):
    """Recognize licence variants used in the posting fixtures."""
    assert normalize_licence(raw) == expected

@pytest.mark.parametrize(
    "required, held, expected",
    [
        ("Valid G2 driver's licence with a clean driving abstract", "G2 driver's licence", True),
        ("Minimum Class 5 License", "G2 driver's licence", True),
        ("Valid driver’s license, as you may be required to move vehicles", "driver's licence", True),
        ("Minimum G2 License with a clean driver's record", "Class 5 driver's licence", True),
        ("Class 1 driver's licence", "G2 driver's licence", False),  # commercial: only word for word
        ("AZ licence", "driver's licence", False),
        ("G2 gas licence", "G2 driver's licence", False),  # the gas technician G2, not a driver's licence
        ("G2", "G2 driver's licence", False),
        ("Valid driver's licence", "Expired G2 driver's licence", False),
    ],
)
def test_drivers_licences_match_in_any_wording(required, held, expected):
    assert licences_match(required, held) == expected


@pytest.mark.parametrize(
    "raw, label",
    [
        ("License: Minimum G2 Driver’s License with a clean driver’s abstract", "G2 driver's licence"),
        ("Minimum class 5 driver’s license with a clean driving record", "Class 5 driver's licence"),
        ("A valid driver's licence, a clean driving record", "driver's licence"),
        ("313A certificate of qualification", "313A certificate of qualification"),
    ],
)
def test_licence_label_is_short_for_drivers_licences(raw, label):
    from ml.qualifications import licence_label

    assert licence_label(raw) == label
