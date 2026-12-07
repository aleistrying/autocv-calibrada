"""Why a real profile got almost no matches (fix/ml-no-match-causes): one test per cause found on 462 live
postings and the 173 hand-labelled ones. Synthetic profiles and posting lines only."""

import pytest

from ai.extract import CVFactDraft, normalize_fact
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import degree_levels, gate_authorization, gate_education, gate_location, gate_work_mode
from ml.score import score
from ml.scorers import must_coverage, skill_levels
from ml.taxonomy import canonicalize


def _profile(facts=(), **kwargs) -> ProfileView:
    return ProfileView(user_id=1, facts=[FactView(id=i, **f) for i, f in enumerate(facts, 1)], **kwargs)


def _posting(**kwargs) -> PostingView:
    req = kwargs.pop("requirements", Requirements())
    return PostingView(id=1, title=kwargs.pop("title", "Data Analyst"), company="Example", requirements=req,
                       **kwargs)


AUTHORIZED = [{"kind": "authorization", "value": "Authorized to work in Canada"}]


# ------------------------------------------------------------------ work mode
def test_unknown_work_mode_passes_when_the_user_takes_any_mode():
    """No work-mode preference means any mode is fine, so a posting that doesn't say is not an open question."""
    assert gate_work_mode(_profile(work_modes=[]), _posting(work_mode="unknown")).status == "PASS"
    assert gate_work_mode(_profile(work_modes=["remote"]), _posting(work_mode="unknown")).status == "UNKNOWN"


# ------------------------------------------------------------------ authorization
@pytest.mark.parametrize("text, facts, expected", [
    ("All offers of employment are contingent upon an individual's ability to secure and maintain the legal "
     "right to work at the company and in the specified work location, if applicable.", AUTHORIZED, "PASS"),
    ("All offers of employment are contingent upon proof of eligibility to work and the individual's ability "
     "to pass a background check.", AUTHORIZED, "PASS"),
    ("Please note that visa sponsorship is not available for this position.", AUTHORIZED, "PASS"),
    ("Canada based applicants only", AUTHORIZED, "PASS"),
    ("le candidat retenu devra être basé au Canada pour pouvoir effectuer son travail.", AUTHORIZED, "PASS"),
    # Without a stated authorization we still ask.
    ("Please note that visa sponsorship is not available for this position.", [], "UNKNOWN"),
    # Not generic: citizenship, US status, a single province, clearance.
    ("The Okta employee must be on US Soil", AUTHORIZED, "UNKNOWN"),
    ("the successful applicant will need to be based in British Columbia, Canada", AUTHORIZED, "UNKNOWN"),
    ("Must be a Canadian citizen", AUTHORIZED, "UNKNOWN"),
    ("Must be eligible for Secret security clearance", AUTHORIZED, "UNKNOWN"),
    ("Visa sponsorship is not available", [{"kind": "authorization", "value": "Not authorized to work in Canada"}],
     "FAIL"),
])
def test_generic_right_to_work_lines_pass_for_an_authorized_user(text, facts, expected):
    posting = _posting(requirements=Requirements(work_authorization_text=text))
    assert gate_authorization(_profile(facts), posting).status == expected


# ------------------------------------------------------------------ remote location
@pytest.mark.parametrize("location, city, expected", [
    ("Canada - Remote (ON, AB, BC, or NS Only)", None, "PASS"),  # Ottawa is in ON
    ("Remote - Calgary; Remote - Montreal; Remote - Toronto", "Toronto", "PASS"),
    ("Remote - Ontario", None, "PASS"),
    ("Canada - Remote (AB, BC, or NS Only)", None, "UNKNOWN"),
    ("Remote - Canada: Select locations", None, "UNKNOWN"),
    ("Vancouver, British Columbia, Canada", "Vancouver", "UNKNOWN"),
])
def test_remote_posting_open_to_one_of_the_users_cities_or_provinces(location, city, expected):
    profile = _profile(locations=["Ottawa", "Toronto"])
    posting = _posting(country="CA", work_mode="remote", city=city, location_text=location)
    assert gate_location(profile, posting).status == expected


# ------------------------------------------------------------------ skills
def test_pl_sql_counts_as_sql_and_escaped_aliases_resolve():
    assert canonicalize("Oracle PL/SQL") == "sql"
    assert canonicalize("pl/sql") == "sql"
    assert canonicalize("nodejs") == "node.js"
    assert canonicalize("r programming") == "r"


def test_an_or_must_have_is_met_by_any_alternative():
    """"Python or R" is one requirement: the user's Python meets it, and it is not listed as missing."""
    profile = _profile([{"kind": "skill", "value": "python", "level": 2}, {"kind": "skill", "value": "sql"}])
    posting = _posting(requirements=Requirements(must_skills=["Python or R", "SQL"]))
    assert must_coverage(profile, posting) == pytest.approx((0.75 + 1.0) / 2)
    result = score(profile, posting)
    assert result.missing_skills == []
    assert result.reasons[0].text.startswith("You have 2 of 2 must-have skills")


def test_missing_skills_agree_with_coverage():
    """A must-have that coverage counts through the user's words is not also listed as missing."""
    profile = _profile([{"kind": "skill", "value": "oracle database administration"}])
    posting = _posting(requirements=Requirements(must_skills=["database administration", "kotlin"]))
    assert must_coverage(profile, posting) == pytest.approx(0.5)
    assert score(profile, posting).missing_skills == ["kotlin"]


def test_ml_frameworks_imply_machine_learning():
    """A CV listing PyTorch or scikit-learn shows machine learning, at that skill's level."""
    levels = skill_levels(_profile([{"kind": "skill", "value": "scikit-learn", "level": 2}]))
    assert levels["machine learning"] == pytest.approx(0.75)
    assert "machine learning" not in skill_levels(_profile([{"kind": "skill", "value": "excel"}]))


# ------------------------------------------------------------------ education
def test_dotted_degree_abbreviations_are_read():
    assert degree_levels("M.S. or Ph.D. in Computer Science or related technical field") == {3, 4}
    assert degree_levels("B.S., M.S., or Ph.D. in Computer Science") == {2, 3, 4}


def test_ms_or_phd_is_a_stretch_not_a_block_for_aim_high():
    profile = _profile([{"kind": "education", "value": "bachelor"}], degree_strictness="aim_high")
    quote = "M.S. or Ph.D. in Machine Learning or related areas"
    posting = _posting(requirements=Requirements(education_min="phd", evidence={"education_min": quote}))
    assert gate_education(profile, posting).status == "PASS"


@pytest.mark.parametrize("value, quote, expected", [
    ("master", "Ontario Graduate Certificate in Artificial Intelligence & Machine Learning", "diploma"),
    ("master", "Postgraduate diploma in Data Analytics", "diploma"),
    ("master", "MSc Computer Science, 2020", "master"),
    ("bachelor", "BSc Computer Science", "bachelor"),
])
def test_a_graduate_certificate_is_never_stored_as_a_masters(value, quote, expected):
    fact = normalize_fact(CVFactDraft(kind="education", value=value, evidence_quote=quote))
    assert fact.value == expected
