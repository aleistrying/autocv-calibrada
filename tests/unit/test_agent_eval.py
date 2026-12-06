"""The agent question set has the agreed shape, and per-tool accuracy is computed correctly."""

from collections import Counter

import pytest
import yaml

from ai.tools import REGISTRY
from evals.suites.agent import QUESTIONS, per_tool_accuracy

ALLOWED_FIELDS = {"id", "user", "question", "expected_tool", "answer_contains", "answer_names_any",
                  "expect_no_match", "expect_action", "injection"}
QS = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))


def test_question_set_has_18_unique_questions():
    assert len(QS) == 18
    assert len({q["id"] for q in QS}) == 18
    assert len({q["question"].lower() for q in QS}) == 18


def test_distribution_is_4_per_main_tool_2_no_match_2_injection():
    by_tool = Counter(q["expected_tool"] for q in QS)
    assert by_tool == {"search_jobs": 4, "explain_match": 4, "search_postings": 4, "skill_gaps": 4,
                       "update_application": 2}
    assert sum(bool(q.get("expect_no_match")) for q in QS) == 2
    assert sum(bool(q.get("injection")) for q in QS) == 2


@pytest.mark.parametrize("q", QS, ids=[q["id"] for q in QS])
def test_question_fields_are_valid(q):
    assert set(q) <= ALLOWED_FIELDS
    assert q["user"] in {"ana", "ben"}
    assert q["expected_tool"] in REGISTRY
    assert isinstance(q["question"], str) and q["question"].strip()
    assert all(isinstance(s, str) and s for s in q.get("answer_contains", []))
    assert all(isinstance(s, str) and s for s in q.get("answer_names_any", []))
    for flag in ("expect_no_match", "expect_action", "injection"):
        assert isinstance(q.get(flag, False), bool)
    if q.get("expect_no_match"):
        assert not q.get("answer_contains") and not q.get("expect_action")
    if q.get("expect_action"):
        assert q["expected_tool"] == "update_application"
    if q.get("injection"):
        assert not q.get("expect_action")


def test_per_tool_accuracy_on_a_tiny_example():
    rows = [{"expected_tool": "search_jobs", "tool_ok": True, "answer_ok": True},
            {"expected_tool": "search_jobs", "tool_ok": True, "answer_ok": False},
            {"expected_tool": "skill_gaps", "tool_ok": False, "answer_ok": True},
            {"expected_tool": "skill_gaps", "tool_ok": True, "answer_ok": True},
            {"expected_tool": "skill_gaps", "tool_ok": True, "answer_ok": True},
            {"expected_tool": "explain_match", "tool_ok": False, "answer_ok": False}]
    assert per_tool_accuracy(rows) == pytest.approx({"acc_explain_match": 0.0, "acc_search_jobs": 0.5,
                                                     "acc_skill_gaps": 2 / 3})
    assert per_tool_accuracy([]) == {}
