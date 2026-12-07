"""Skill-gap questions are checked on content (a gap skill the tool returned), not on the fake's wording.

On Claude Haiku, q07, q17 and q18 failed every run although the answers were right: they named the gap skills
("account reconciliation", "R", "lean manufacturing") but not the literal phrase "skill gaps", which only the
fake provider's fixed sentence ("Skill gaps in 4 jobs: ...") always contains.
"""

import pytest
import yaml

from ai.tools import run_tool
from evals.sandbox import seeded_session, user_by_key
from evals.suites.agent import QUESTIONS, names_any

QS = {q["id"]: q for q in yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))}
SKILL_GAP_QS = [q for q in QS.values() if q["expected_tool"] == "skill_gaps"]
ROLE = {"q17": "data", "q18": "mechanical engineering"}  # the role the question names (agent_system v2+)


def test_names_any_matches_whole_words_only():
    assert names_any("You could learn R next.", ["R"])
    assert names_any("Missing: R (Data Analyst, Public Health).", ["r"])
    assert not names_any("Your recent roles are strong.", ["R"])  # "r" inside words does not count
    assert not names_any("Try R-Studio projects", ["R"])  # a hyphenated word is not the skill R
    assert names_any("Lean Manufacturing is a nice-to-have.", ["lean manufacturing"])
    assert names_any("anything", [])


def test_no_skill_gap_question_asks_for_the_fakes_wording():
    for q in SKILL_GAP_QS:
        assert "skill gaps" not in [s.lower() for s in q.get("answer_contains", [])], q["id"]


@pytest.mark.parametrize("qid", ["q07", "q08", "q17", "q18"])
def test_expected_names_are_gaps_the_tool_returns(qid):
    """The eval may only demand skills the tool itself returns for that user (and role)."""
    q = QS[qid]
    with seeded_session() as session:
        result = run_tool(session, user_by_key(session, q["user"]), "skill_gaps",
                          {"role": ROLE[qid]} if qid in ROLE else {})
    gaps = {item["skill"].lower() for item in result.data["items"]}
    assert q["answer_names_any"] and {t.lower() for t in q["answer_names_any"]} <= gaps


def test_real_model_style_answers_pass_and_empty_ones_fail():
    """Answers Haiku really gave (2026-12-06 run) pass; an answer that names no gap still fails."""
    haiku_q07 = ("Across your saved jobs, these skills are missing. Required: account reconciliation and QuickBooks "
                 "(Staff Accountant), e-discovery (e-Discovery Analyst), and financial modeling (Financial Analyst).")
    haiku_q17 = ("Across the data-related jobs I checked (postings 5, 8 and 22), the only skill gap I found is R. "
                 "It is listed as a nice-to-have in Data Analyst, Public Health.")
    haiku_q18 = ("The only skill gap found across the mechanical engineering jobs I checked is lean manufacturing.")
    assert names_any(haiku_q07, QS["q07"]["answer_names_any"])
    assert names_any(haiku_q17, QS["q17"]["answer_names_any"])
    assert names_any(haiku_q18, QS["q18"]["answer_names_any"])
    assert not names_any("You have no clear gaps; keep applying.", QS["q18"]["answer_names_any"])
