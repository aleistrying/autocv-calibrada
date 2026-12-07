"""degree_strictness preference: rows M1-M7 of docs/EDUCATION_RULES.md. Synthetic profiles and postings only.

"strict" (the default) keeps the lead's rule: a required degree above yours blocks. "aim_high" shows a master's
job to a bachelor's holder lower in the list (half education credit, Possible at most) instead of blocking it.
"""

from datetime import timedelta

import pytest

from backend.app.schemas import PreferencesIn
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.gates import STRETCH_REASON, gate_education
from ml.score import score_many

BA = ("bachelor", "Bachelor of Science in Computer Science, 2019 to 2023")
DIP = ("diploma", "College Diploma in Business Administration, 2018")
GC = ("diploma", "Ontario College Graduate Certificate in Artificial Intelligence, 2025")
SKILLS = ["python", "sql"]


def profile(*education, strictness="aim_high", years=None) -> ProfileView:
    facts = [FactView(id=i + 1, kind="education", value=v, evidence_quote=q) for i, (v, q) in enumerate(education)]
    facts += [FactView(id=50 + i, kind="skill", value=s, level=3) for i, s in enumerate(SKILLS)]
    if years is not None:
        facts.append(FactView(id=99, kind="experience", value="Professional experience", years=years))
    return ProfileView(user_id=1, facts=facts, locations=["Ottawa, ON"], work_modes=["hybrid"],
                       target_titles=["Data Scientist"], degree_strictness=strictness)


def posting(need="master", line="Master's degree required", title="Data Scientist", description="",
            pid=1) -> PostingView:
    reqs = Requirements(education_min=need, must_skills=SKILLS, evidence={"education_min": line} if line else {})
    return PostingView(id=pid, title=title, company="Example Co", description=description, city="Ottawa",
                       province="ON", country="CA", location_text="Ottawa, ON", work_mode="hybrid",
                       published_at=REFERENCE_NOW - timedelta(days=2), status="active", requirements=reqs)


MATRIX = [
    ("M1 bachelor's for master's", [BA], posting(), "PASS", "Shown lower"),
    ("M2 bachelor's + certificate for master's", [BA, GC], posting(), "PASS", "Shown lower"),
    ("M3 asks for research or publications", [BA],
     posting(description="You bring research experience and a record of peer-reviewed publications."),
     "UNKNOWN", "needs your answer"),
    ("M4 PhD still blocks", [BA], posting("phd", "PhD required"), "FAIL", "Requires a PhD"),
    ("M5 diploma for master's still blocks", [DIP], posting(), "FAIL", "you have a diploma"),
    ("M6 regulated title still blocks", [BA],
     posting(line="Accredited master's required", title="Intern Architect"), "FAIL", "legal condition"),
    ("M7 an alternative path still comes first", [BA],
     posting(line="Master's degree, or Bachelor's degree + 3 years of relevant experience"), "PASS",
     "you have both"),
]


@pytest.mark.parametrize("row, cv, post, expected, reason", MATRIX, ids=[r[0] for r in MATRIX])
def test_aim_high_matrix(row, cv, post, expected, reason):
    years = 4 if row.startswith("M7") else None
    gate = gate_education(profile(*cv, years=years), post)
    assert gate.status == expected, gate.reason
    assert reason in gate.reason


def test_strict_is_the_default_and_keeps_todays_rule():
    assert ProfileView(user_id=1).degree_strictness == "strict"
    assert PreferencesIn().degree_strictness == "strict"
    assert gate_education(profile(BA, strictness="strict"), posting()).status == "FAIL"  # C3
    assert gate_education(profile(BA, GC, strictness="strict"), posting()).status == "UNKNOWN"  # F1


def test_a_stretch_is_shown_lower_and_never_strong():
    """Same skills, same place: the master's job is possible and ranked under the job that fits the degree."""
    fits = posting(need="bachelor", line="Bachelor's degree required", pid=1)
    stretch = posting(pid=2)
    by_id = {m.posting_id: m for m in score_many(profile(BA), [fits, stretch], REFERENCE_NOW, active="weighted")}
    assert by_id[1].fit_label == "strong"
    assert by_id[2].eligibility == "PASS" and by_id[2].fit_label == "possible"
    assert by_id[2].fit < by_id[1].fit
    assert any(g.reason == STRETCH_REASON for g in by_id[2].gates)
    assert any(r.text == STRETCH_REASON and r.kind == "lower" for r in by_id[2].reasons)


def test_strict_user_sees_the_same_job_blocked():
    result = score_many(profile(BA, strictness="strict"), [posting()], REFERENCE_NOW, active="weighted")[0]
    assert result.eligibility == "FAIL"
