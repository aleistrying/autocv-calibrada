"""Extraction prompts (cv_extract v1-v6, job_extract v1-v4): pins, nulls, evidence quotes, labelled dataset.

All offline: the fake provider's extraction rules depend on the prompt version (ai/fake_llm.py).
"""

import pytest

from ai import fake_llm
from ai.extract import CVExtraction, extract_facts, extract_requirements
from ai.llm import build_request, complete_json
from ai.prompts import available, load
from ai.redact import redact
from backend.app.config import get_settings
from evals.suites.extraction import load_dataset, score_cv, score_posting
from ingest.contracts import Requirements

CV = """Sam Placeholder
sam.placeholder@example.com | 613-555-0100
SUMMARY
Analyst with 4 years of experience in SQL and Python for public sector teams.
- Built Tableau reports.
SKILLS: MATLAB, Python (basic), Tableau (advanced)
CPA candidate, writing the CFE in 2027
"""

POSTING = """Requirements:
- Experience with SQL
- Bachelor's degree in a related field
- 3 to 5 years of relevant experience
- Tableau is an asset
"""


@pytest.fixture
def pins(monkeypatch):
    def set_pins(value: str):
        monkeypatch.setenv("PROMPT_PINS", value)
        get_settings.cache_clear()

    yield set_pins
    monkeypatch.setenv("PROMPT_PINS", "")
    get_settings.cache_clear()


def facts(version: int) -> dict:
    out = fake_llm.cv_extract(f"<cv>{redact(CV)[0]}</cv>", version)["facts"]
    return {(f["kind"], f["value"]): f for f in out}


def test_versions_on_disk_and_latest_is_default():
    assert available("cv_extract")[:5] == [1, 2, 3, 4, 5]
    for name in ("cv_extract", "job_extract"):
        assert available(name)[:3] == [1, 2, 3]
        assert load(name).version == str(available(name)[-1])
        for v in (1, 2, 3):
            p = load(name, v)
            assert p.header["version"] == v and "know" in p.system.lower()


def test_prompt_pins_choose_the_version_sent_to_the_provider(pins):
    pins("cv_extract=1,job_extract=v2")
    assert build_request("cv_extract", {"cv_text": "x"}, CVExtraction).prompt_version == "1"
    assert build_request("job_extract", {"posting_text": "x"}, Requirements).prompt_version == "2"
    pins("")
    assert build_request("cv_extract", {"cv_text": "x"}, CVExtraction).prompt_version == "6"


def test_pinned_version_changes_the_fake_answer(pins):
    pins("job_extract=1")
    assert extract_requirements(POSTING).education_equivalent_experience is False  # v1 guesses "false"
    pins("job_extract=2")
    assert extract_requirements(POSTING).education_equivalent_experience is None


def test_v1_guesses_where_v2_returns_null():
    v1, v2 = facts(1), facts(2)
    assert v1[("skill", "matlab")]["level"] == 1  # v1 reads "(basic)" from the NEXT item
    assert v2[("skill", "matlab")]["level"] is None  # no level stated for MATLAB
    assert v1[("skill", "sql")]["years"] == 4 and v2[("skill", "sql")]["years"] is None  # 4 = overall experience
    assert v2[("experience", "Professional experience")]["years"] == 4
    assert ("licence", "CPA") in v1 and ("licence", "CPA") not in v2  # a candidate does not hold the licence
    # First seen in a line without a level word; v2 does not look further, so null (a miss, not a guess).
    assert v2[("skill", "tableau")]["level"] is None and v2[("skill", "python")]["level"] is None


def test_v3_uses_a_level_stated_elsewhere_in_the_cv():
    v3 = facts(3)
    assert v3[("skill", "tableau")]["level"] == 3 and v3[("skill", "python")]["level"] == 1
    assert v3[("skill", "matlab")]["level"] is None


def test_cv_v4_prompt_asks_for_years_from_date_ranges():
    """Every fake rule matches its prompt: only v4 asks to count overall years from date ranges."""
    assert "date ranges" not in load("cv_extract", 3).system
    v4 = load("cv_extract", 4).system
    assert "date ranges" in v4 and "overlapping ranges count once" in v4 and '"Present" means today' in v4


def test_job_v2_nulls_and_v3_examples():
    v1, v2, v3 = (fake_llm.job_extract(f"<posting>{POSTING}</posting>", v) for v in (1, 2, 3))
    assert v1["education_equivalent_experience"] is False and v2["education_equivalent_experience"] is None
    assert "tableau" in v2["must_skills"] and v3["nice_skills"] == ["tableau"]  # asset line (v3 example)
    assert v2["years_experience_min"] == 5 and v3["years_experience_min"] == 3  # range -> minimum (v3 example)
    no_heading = "You will build Power BI dashboards.\nExperience with SQL is required."
    assert "power bi" in fake_llm.job_extract(no_heading, 1)["must_skills"]  # v1: responsibility read as a requirement
    assert fake_llm.job_extract(no_heading, 2)["must_skills"] == ["sql"]


@pytest.mark.parametrize("version", [1, 2, 3, 4, 5])
def test_every_evidence_quote_is_a_substring_of_the_source(version):
    postings, cvs = load_dataset()
    for item in postings:
        out = fake_llm.job_extract(f"<posting>{item['text']}</posting>", version)
        for field, quote in out["evidence"].items():
            assert quote and quote in item["text"], (item["id"], field)
    for item in cvs:
        seen = redact(item["text"])[0]
        for f in fake_llm.cv_extract(f"<cv>{seen}</cv>", version)["facts"]:
            assert f["evidence_quote"] and f["evidence_quote"] in seen, (item["id"], f["value"])


@pytest.mark.parametrize("version", [2, 3, 4])
def test_from_v2_every_filled_field_has_evidence(version):
    for item in load_dataset()[0]:
        out = fake_llm.job_extract(f"<posting>{item['text']}</posting>", version)
        filled = [k for k, v in out.items() if k != "evidence" and v not in (None, [], "")]
        assert set(filled) <= set(out["evidence"]), item["id"]


def test_dataset_has_12_postings_and_5_synthetic_cvs():
    postings, cvs = load_dataset()
    assert len(postings) == 12 and len(cvs) == 5
    assert len({p["id"] for p in postings}) == 12
    for cv in cvs:
        assert "@example.com" in cv["text"]  # fictional contact details only
        assert all(len(f) == 4 for f in cv["facts"])


def test_scorers_count_null_vs_guess():
    gold = {"must_skills": ["sql"], "nice_skills": [], "education_min": "bachelor",
            "education_equivalent_experience": None, "years_experience_min": None, "languages_required": [],
            "languages_preferred": [], "licences_required": [], "work_authorization_text": None}
    guessed = {**gold, "education_equivalent_experience": False, "nice_skills": ["excel"],
               "evidence": {"must_skills": "SQL"}}
    s = score_posting(gold, guessed, "SQL")
    assert s["null_guess_errors"] == 2 and s["education_equivalent_experience"] == 1.0  # false == null for matching
    assert score_posting(gold, None, "SQL")["json_valid"] == 0.0
    c = score_cv([["skill", "sql", None, None]], [{"kind": "skill", "value": "SQL", "level": 2, "years": None,
                                                   "evidence_quote": "SQL"}], "SQL")
    assert c["fact_f1"] == 1.0 and c["null_guess_errors"] == 1 and c["level_accuracy"] == 0.0


def test_extract_facts_still_redacts_before_the_model(monkeypatch):
    seen = []
    import ai.extract

    def spy(name, values, *args, **kwargs):
        seen.append(values["cv_text"])
        return complete_json(name, values, *args, **kwargs)

    monkeypatch.setattr(ai.extract, "complete_json", spy)
    extract_facts(CV)
    assert "sam.placeholder@example.com" not in seen[0] and "613-555-0100" not in seen[0]


def test_cv_v5_asks_for_recall_without_copying_the_eval_cvs():
    """v5 (from a Haiku run that missed skills named only in bullets or titles) asks for every skill the CV shows,
    wherever it is. Its new text must not copy the eval CVs: a phrase of an eval CV in the prompt would leak the
    answer. (Example 3, from v3, already shares one line with ex-cv05; v5 adds no other.)"""
    v4, v5 = load("cv_extract", 4).system, load("cv_extract", 5).system
    assert "precision matters more than recall" in v4 and "precision matters more than recall" not in v5
    assert "## Where skills are" in v5 and "experience" in v5 and "job title" in v5
    assert "kind of employer" in v5 and "abbreviation" in v5
    assert v4.split("## When you don't know")[1].split("- domain:")[0] in v5  # level/years/licence rules kept
    new_text = "\n".join(line for line in v5.splitlines() if line not in v4.splitlines())
    _, cvs = load_dataset()
    for cv in cvs:
        for line in cv["text"].splitlines():
            line = line.strip(" -")
            if len(line) > 25:
                assert line not in new_text, (cv["id"], line)


def test_cv_v5_fake_rules_equal_v4():
    """The fake already reads skills from every line, so v5 has no fake rule of its own: same facts as v4."""
    _, cvs = load_dataset()
    for cv in cvs:
        seen = f"<cv>{redact(cv['text'])[0]}</cv>"
        assert fake_llm.cv_extract(seen, 5) == fake_llm.cv_extract(seen, 4), cv["id"]


ALTERNATIVES = """Requirements:
- 2+ years of software development experience
- Proficiency in one or more of Python, Java or Go
- Hands-on experience with a framework such as PyTorch or TensorFlow
- Experience with Java or Kotlin
- Python and SQL, or equivalent experience
- Strong grasp of data structures and algorithms
"""


def test_job_v4_keeps_alternatives_as_one_must_have():
    v3 = fake_llm.job_extract(f"<posting>{ALTERNATIVES}</posting>", 3)["must_skills"]
    v4 = fake_llm.job_extract(f"<posting>{ALTERNATIVES}</posting>", 4)["must_skills"]
    assert {"python", "java", "go", "pytorch", "tensorflow", "kotlin"} <= set(v3)  # v3: every alternative required
    assert {"python or java or go", "pytorch or tensorflow", "java or kotlin"} <= set(v4)
    assert {"python", "sql"} <= set(v4)  # "Python and SQL": both required, "or equivalent" is not an alternative


def test_job_v4_fundamentals_only_without_a_degree_or_two_years():
    with_years = fake_llm.job_extract(f"<posting>{ALTERNATIVES}</posting>", 4)
    assert "data structures" not in with_years["must_skills"] and "algorithms" not in with_years["must_skills"]
    no_bar = ALTERNATIVES.replace("- 2+ years of software development experience\n", "")
    out = fake_llm.job_extract(f"<posting>{no_bar}</posting>", 4)
    assert {"data structures", "algorithms"} <= set(out["must_skills"])
    degree = "Requirements:\n- Bachelor's degree in Computer Science\n- Knowledge of object-oriented design\n- Git"
    assert fake_llm.job_extract(f"<posting>{degree}</posting>", 4)["must_skills"] == ["git"]


def test_job_v4_prompt_states_both_rules_and_is_the_default():
    v4 = load("job_extract", 4)
    assert load("job_extract").version == "4"
    assert '" or "' in v4.system and "one or more of" in v4.system
    assert "data structures" in v4.system and "2+ years" in v4.system
    assert "{{posting_text}}" in v4.user_template


def test_or_group_counts_as_one_requirement_met_by_any_alternative():
    """The scorer already reads "x or y" as one must-have (ml/scorers.py must_weight); v4 now writes them."""
    from ml.scorers import must_weight

    assert must_weight("python or java or go", {"go": 1.0}, {}) == 1.0
    assert must_weight("pytorch or tensorflow", {"python": 1.0}, {}) == 0.0


@pytest.mark.parametrize("version", [1, 2, 3, 4])
@pytest.mark.parametrize("line", [
    "Founded 150 years ago, we build payment tools.",
    "For over 30 years we have served our clients.",
    "We have been in business for 30 years.",
    "Must be 18 years of age or older.",
    "Applicants must be at least 18 years old.",
    "A company with 75 years of history in Canada.",
])
def test_company_and_legal_age_are_not_years_of_experience(line, version):
    out = fake_llm.job_extract(f"<posting>Requirements:\n- {line}\n- SQL\n</posting>", version)
    assert out["years_experience_min"] is None


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_real_experience_years_still_count_next_to_company_age(version):
    text = ("<posting>Requirements:\n- We have served clients for over 30 years.\n"
            "- 3+ years of SQL experience\n</posting>")
    assert fake_llm.job_extract(text, version)["years_experience_min"] == 3
