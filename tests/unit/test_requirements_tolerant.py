"""Nova's real bad payloads (job_extract v4) must still yield Requirements instead of failing the extraction."""

import pytest
from pydantic import ValidationError

from ingest.contracts import Requirements


@pytest.mark.parametrize("raw,expected", [
    ("bachelor's", "bachelor"), ("Bachelor's degree", "bachelor"), ("Master's degree", "master"),
    ("PhD", "phd"), ("high school", "none"), ("none", "none"), ("N/A", None), ("not specified", None),
    (None, None),
])
def test_education_variants_map_to_the_enum(raw, expected):
    assert Requirements(education_min=raw, must_skills=["sql"]).education_min == expected


def test_list_and_number_evidence_become_strings():
    r = Requirements.model_validate({
        "must_skills": ["sql"],
        "evidence": {"must_skills": ["5+ years SQL", "Python"], "work_authorization_text": ["Must be authorized"],
                     "languages_preferred": ["French an asset"], "years_experience_min": 5, "domain": None}})
    assert r.evidence["must_skills"] == "5+ years SQL; Python"
    assert r.evidence["years_experience_min"] == "5"
    assert "domain" not in r.evidence
    assert r.must_skills == ["sql"], "the extracted skills are kept, not thrown away"


def test_real_type_errors_still_fail():
    with pytest.raises(ValidationError):
        Requirements(must_skills="sql")
