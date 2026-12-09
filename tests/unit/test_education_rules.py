"""Education gate: one test row per row of docs/EDUCATION_RULES.md, plus the fake extractor's degree rules.

A required degree above the user's is a FAIL. It is UNKNOWN (ask) when the user is studying for it, holds a
graduate certificate one step below it, or the posting offers an alternative we can't fully check. Synthetic
postings and profiles only.
"""

from datetime import UTC, datetime

import pytest

from ai import fake_llm
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import gate_education, user_education_rank

NOW = datetime(2026, 12, 6, tzinfo=UTC)
VERSIONS = [1, 2, 3]

# CV education lines, as (value, evidence_quote) the way cv_extract gives them.
NONE = ("none", "No post-secondary education")
DIP = ("diploma", "College Diploma in Business Administration, 2018")
BA = ("bachelor", "Bachelor of Science in Computer Science, 2019 to 2023")
MA = ("master", "Master of Science in Statistics, 2023 to 2025")
PHD = ("phd", "PhD in Physics, 2015 to 2020")
GC = ("diploma", "Ontario College Graduate Certificate in Artificial Intelligence, 2025")
GC_NOW = ("diploma", "Postgraduate Certificate in Machine Learning, expected 2027")
BA_NOW = ("bachelor", "BSc Computer Science, expected 2027")
MA_NOW = ("master", "MSc Data Science (in progress)")

REQ_LINE = {"diploma": "College diploma required", "bachelor": "Bachelor's degree required",
            "master": "Master's degree required", "phd": "PhD required"}
OR_YEARS = "Master's degree, or Bachelor's degree + 3 years of relevant experience"
OR_PUBS = "PhD, or Master's degree with publications at ML conferences"
OR_EQUIV = "Bachelor's degree or equivalent experience"
OR_EQUIV_N = "Bachelor's degree or 4 years of equivalent experience"
OR_INDUSTRY = "PhD in a quantitative field, or 3+ years of applied ML work"
STUDENT_OPTION = "Bachelor's degree in a technical field, or currently working toward one"
PURSUING = "Currently pursuing a Bachelor's or Master's degree in Computer Science or a related field"
ENROLLED_GRAD = "Currently enrolled in an MS or PhD program in Machine Learning"
IN_PROGRESS = "MS/PhD in progress in a quantitative field"
PROGRAM_ONLY = "Only open to students enrolled in the Example College co-op program (bachelor's level)"
RECENT = "Recent graduate with a Bachelor's degree"
RELATED = "Bachelor's degree in Computer Science or a related field"


def profile(*education: tuple[str, str], years: float | None = None) -> ProfileView:
    facts = [FactView(id=i + 1, kind="education", value=v, evidence_quote=q) for i, (v, q) in enumerate(education)]
    if years is not None:
        facts.append(FactView(id=99, kind="experience", value="Professional experience", years=years))
    return ProfileView(user_id=1, facts=facts)


def posting(need: str | None, line: str | None = None, title: str = "Data Analyst",
            equivalent: bool | None = None) -> PostingView:
    line = line if line is not None else REQ_LINE.get(need or "", "")
    reqs = Requirements(education_min=need, education_equivalent_experience=equivalent,
                        evidence={"education_min": line} if line else {})
    return PostingView(id=1, title=title, company="Example Co", requirements=reqs, published_at=NOW)


# (matrix row, CV education, CV years, required level, posting line (None = "<level> required"), title,
#  equivalent flag, expected status, a piece of the reason)
MATRIX = [
    ("A1 no requirement", [BA], None, None, None, "Data Analyst", None, "PASS", "No degree"),
    ("B1 has the degree", [BA], None, "bachelor", None, "Data Analyst", None, "PASS", "you have it"),
    ("B2 has more", [MA], None, "bachelor", None, "Data Analyst", None, "PASS", "you have it"),
    ("B3 PhD for master's", [PHD], None, "master", None, "Data Analyst", None, "PASS", "you have it"),
    ("B4 bachelor's for diploma", [BA], None, "diploma", None, "Data Analyst", None, "PASS", "you have it"),
    ("B5 related field not checked", [BA], None, "bachelor", RELATED, "Data Analyst", None, "PASS", "you have it"),
    ("C1 diploma for bachelor's", [DIP], None, "bachelor", None, "Data Analyst", None, "FAIL", "you have a diploma"),
    ("C2 none for bachelor's", [NONE], None, "bachelor", None, "Data Analyst", None, "FAIL", "no degree"),
    ("C3 bachelor's for master's", [BA], None, "master", None, "Data Analyst", None, "FAIL",
     "you have a bachelor's"),
    ("C4 master's for PhD", [MA], None, "phd", None, "Data Analyst", None, "FAIL", "you have a master's"),
    ("C5 none for diploma", [NONE], None, "diploma", None, "Data Analyst", None, "FAIL", "no degree"),
    ("C6 bachelor's + cert for PhD", [BA, GC], None, "phd", None, "Data Analyst", None, "FAIL",
     "a bachelor's and a graduate certificate"),
    ("D1 preferred", [BA], None, "master", "Master's degree preferred", "Data Analyst", None, "PASS",
     "not required"),
    ("D2 an asset", [NONE], None, "phd", "A PhD is an asset", "Data Analyst", None, "PASS", "not required"),
    ("D3 required + preferred line", [DIP], None, "bachelor",
     "Bachelor's degree required; Master's degree preferred", "Data Analyst", None, "FAIL", "Requires"),
    ("E1 studying for the master's", [BA, MA_NOW], None, "master", None, "Data Analyst", None, "UNKNOWN",
     "working toward"),
    ("E2 studying for the bachelor's", [BA_NOW], None, "bachelor", None, "Data Analyst", None, "UNKNOWN",
     "working toward"),
    ("E3 studying below the level", [MA_NOW], None, "phd", None, "Data Analyst", None, "FAIL", "Requires a PhD"),
    ("F1 cert vs master's", [BA, GC], None, "master", None, "Data Analyst", None, "UNKNOWN",
     "graduate certificate"),
    ("F2 cert in progress vs master's", [BA, GC_NOW], None, "master", None, "Data Analyst", None, "UNKNOWN",
     "in progress"),
    ("F3 cert only vs bachelor's", [GC], None, "bachelor", None, "Data Analyst", None, "UNKNOWN",
     "graduate certificate"),
    ("F4 diploma + cert vs bachelor's", [DIP, GC], None, "bachelor", None, "Data Analyst", None, "UNKNOWN",
     "graduate certificate"),
    ("F5 diploma + cert vs master's", [DIP, GC], None, "master", None, "Data Analyst", None, "FAIL",
     "a diploma and a graduate certificate"),
    ("F6 bachelor's + cert vs bachelor's", [BA, GC], None, "bachelor", None, "Data Analyst", None, "PASS",
     "you have it"),
    ("F7 cert only vs PhD", [GC], None, "phd", None, "Data Analyst", None, "FAIL", "a graduate certificate"),
    ("G1 lower degree + enough years", [BA], 4, "bachelor", OR_YEARS, "Data Analyst", None, "PASS",
     "you have both"),
    ("G2 lower degree, 1 year short", [BA], 2, "bachelor", OR_YEARS, "Data Analyst", None, "UNKNOWN",
     "close enough"),
    ("G3 lower degree, 2+ years short", [BA], 0.5, "bachelor", OR_YEARS, "Data Analyst", None, "FAIL",
     "0.5 years"),
    ("G4 lower degree, years unknown", [BA], None, "bachelor", OR_YEARS, "Data Analyst", None, "UNKNOWN",
     "couldn't find"),
    ("G5 higher alternative held", [MA], None, "bachelor", OR_YEARS, "Data Analyst", None, "PASS", "you have it"),
    ("G6 publications alternative", [MA], None, "master", OR_PUBS, "Research Scientist", None, "UNKNOWN",
     "publications"),
    ("G7 neither alternative", [BA], None, "master", OR_PUBS, "Research Scientist", None, "FAIL", "Requires"),
    ("G8 equivalent experience, no number", [DIP], 3, "bachelor", OR_EQUIV, "Data Analyst", True, "UNKNOWN",
     "equivalent experience"),
    ("G9 equivalent years met", [DIP], 5, "bachelor", OR_EQUIV_N, "Data Analyst", True, "PASS", "you have them"),
    ("G10 equivalent years far short", [DIP], 1, "bachelor", OR_EQUIV_N, "Data Analyst", True, "FAIL",
     "1 years"),
    ("G11 or N years instead, met", [BA], 5, "phd", OR_INDUSTRY, "ML Programmer", None, "PASS", "instead"),
    ("G12 or N years instead, far short", [BA], 1, "phd", OR_INDUSTRY, "ML Programmer", None, "FAIL",
     "3+ years"),
    ("G13 several degrees, extractor took the higher", [BA], None, "phd", "MSc or PhD in a technical field",
     "Systems Developer", None, "FAIL", "Requires a master's degree"),
    ("G14 degree only shortens the years (stale extraction)", [BA], None, "master",
     "5+ years of data engineering work (or 4+ with Master’s)", "ML Engineer", None,
     "PASS", "only lowers the years"),
    ("H6 students one option, user graduated", [BA], None, "bachelor", STUDENT_OPTION, "Software Intern", None,
     "PASS", "you have it"),
    ("H7 students one option, user studying", [BA_NOW], None, "bachelor", STUDENT_OPTION, "Software Intern",
     None, "PASS", "Accepts current students"),
    ("H8 students one option, neither", [DIP], None, "bachelor", STUDENT_OPTION, "Software Intern", None, "FAIL",
     "you have a diploma"),
    ("H1 pursuing, user graduated", [BA], None, "bachelor", PURSUING, "ML Intern", None, "UNKNOWN",
     "if graduates are considered"),
    ("H2 pursuing, user studying at a named level", [BA, MA_NOW], None, "bachelor", PURSUING, "ML Intern", None,
     "PASS", "you are one"),
    ("H3 enrolled grad program, user an undergrad", [BA_NOW], None, "master", ENROLLED_GRAD, "ML Intern", None,
     "FAIL", "studying for a bachelor's"),
    ("H4 pursuing, user in a certificate program (strict)", [BA, GC_NOW], None, "bachelor", PURSUING, "ML Intern",
     None, "UNKNOWN", "graduate certificate program"),
    ("H4b master's or PhD students, user in a certificate program", [BA, GC_NOW], None, "master", IN_PROGRESS,
     "ML Intern", None, "UNKNOWN", "graduate certificate program"),
    ("H5b certificate student vs PhD students", [BA, GC_NOW], None, "phd", "Currently enrolled in a PhD program",
     "Research Intern", None, "FAIL", "PhD students"),
    ("H5 MS/PhD in progress, user graduated", [BA], None, "master", IN_PROGRESS, "ML Intern", None, "UNKNOWN",
     "if graduates are considered"),
    ("I1 program-only, not a student", [BA], None, "bachelor", PROGRAM_ONLY, "Data Co-op Student", None, "FAIL",
     "named program"),
    ("I2 program-only, a student", [BA_NOW], None, "bachelor", PROGRAM_ONLY, "Data Co-op Student", None,
     "UNKNOWN", "check that yours"),
    ("J1 regulated, below", [DIP], None, "bachelor", "Degree required for registration", "Registered Nurse",
     None, "FAIL", "legal condition"),
    ("J2 regulated, studying", [BA, MA_NOW], None, "master", "Accredited master's required", "Intern Architect",
     None, "FAIL", "legal condition"),
    ("J3 regulated, has it", [BA], None, "bachelor", "Degree required for registration", "Corporate Lawyer",
     None, "PASS", "you have it"),
    ("K1 education unknown", [], None, "bachelor", None, "Data Analyst", None, "UNKNOWN", "don't know"),
    ("L1 recent graduate", [BA], None, "bachelor", RECENT, "Junior Analyst", None, "UNKNOWN", "graduation date"),
]


@pytest.mark.parametrize("row, cv, years, need, line, title, equivalent, expected, reason", MATRIX,
                         ids=[r[0] for r in MATRIX])
def test_education_matrix(row, cv, years, need, line, title, equivalent, expected, reason):
    gate = gate_education(profile(*cv, years=years), posting(need, line, title, equivalent))
    assert gate.status == expected, gate.reason
    assert reason in gate.reason


def test_certificate_is_not_ranked_as_a_diploma():
    assert user_education_rank(profile(GC)) is None
    assert user_education_rank(profile(BA, GC)) == 2


def test_a_degree_in_progress_is_not_a_completed_one():
    assert user_education_rank(profile(BA, MA_NOW)) == 2


# ------------------------------------------------------------------ the fake extractor's degree rules
def _extracted(text: str, version: int) -> Requirements:
    return Requirements(**fake_llm.job_extract(f"<posting>Requirements:\n- {text}\n</posting>", version))


@pytest.mark.parametrize("v", VERSIONS)
def test_several_degrees_on_one_line_give_the_lowest(v):
    assert _extracted(PURSUING, v).education_min == "bachelor"


@pytest.mark.parametrize("v", VERSIONS)
def test_degree_that_only_shortens_the_years_is_not_an_education_requirement(v):
    reqs = _extracted("4+ years of engineering experience (or 3+ with a Master's) building systems in Python", v)
    assert reqs.education_min is None
    assert reqs.years_experience_min == 4


@pytest.mark.parametrize("v", VERSIONS)
@pytest.mark.parametrize("text, expected", [(PURSUING, "UNKNOWN"), (ENROLLED_GRAD, "UNKNOWN"),
                                            ("Master's degree in Statistics required", "FAIL"),
                                            ("Master's degree in Statistics preferred", "PASS")])
def test_end_to_end_from_posting_text(text, expected, v):
    reqs = _extracted(text, v)
    view = PostingView(id=1, title="Machine Learning Engineer", company="Example Co", requirements=reqs)
    assert gate_education(profile(BA), view).status == expected


def test_cv_graduate_certificate_line_is_kept_with_its_quote():
    cv = "EDUCATION\nOntario College Graduate Certificate in Artificial Intelligence, 2025\n"
    edu = [f for f in fake_llm.cv_extract(cv)["facts"] if f["kind"] == "education"]
    assert edu == [{"kind": "education", "value": "diploma",
                    "evidence_quote": "Ontario College Graduate Certificate in Artificial Intelligence, 2025"}]


# ------------------------------------------------------------------ "Master's or PhD" is not "PhD required"
BACHELOR = ("Bachelor", "Bachelor of Science")


@pytest.mark.parametrize("v", VERSIONS)
@pytest.mark.parametrize("text", ["MSc or PhD in Computer Science", "MS/PhD in Statistics", "M.S. or Ph.D. in physics"])
def test_abbreviated_master_or_phd_asks_for_the_master(text, v):
    assert _extracted(text, v).education_min == "master"


@pytest.mark.parametrize("v", VERSIONS)
@pytest.mark.parametrize("text", ["PhD a plus", "A PhD is a plus", "Ph.D. preferred", "Doctorate preferred"])
def test_a_preferred_phd_is_not_a_requirement(text, v):
    reqs = _extracted(text, v)
    gate = gate_education(profile(BACHELOR), PostingView(id=1, title="t", company="c", requirements=reqs,
                                                         description=text))
    assert gate.status == "PASS"
