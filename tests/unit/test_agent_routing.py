"""Fake-provider agent routing per agent_system version: v2 learns pay and learn/study intents, v1 stays as it was."""

import json

import pytest

from ai.contracts import LLMRequest
from ai.fake_llm import respond, role_from, route_question
from ai.prompts import load
from ai.tools import title_matches_role


def first_tool(question: str, version: str) -> dict:
    """What the fake provider replies to the first agent step, through the same entry point the agent uses."""
    user = f"<tool_results>\n(no tool called yet)\n</tool_results>\n\n<question>{question}</question>"
    req = LLMRequest(prompt_name="agent_system", prompt_version=version, system="", user=user)
    return json.loads(respond(req))


@pytest.mark.parametrize("question", [
    "What does the CAD Technician job pay?",
    "What is the salary for the Paralegal role?",
    "How much are the wages at the HVAC Service Technician job?",
    "What compensation does the Staff Accountant posting offer?",
])
def test_v2_sends_pay_questions_to_the_posting_text_tool(question):
    step = first_tool(question, "2")
    assert step["tool"] == "search_postings"
    assert "salary" in step["args"]["query"]


@pytest.mark.parametrize(("question", "role"), [
    ("What do I need to study to be ready for mechanical engineering jobs?", "mechanical engineering"),
    ("Which skills should I learn next to qualify for more data roles?", "data"),
    ("How do I prepare for nursing positions?", "nursing"),
    ("Am I ready for accounting roles?", "accounting"),
    ("What should I study next?", None),
])
def test_v2_sends_learn_and_ready_questions_to_skill_gaps_with_a_role(question, role):
    step = first_tool(question, "2")
    assert step["tool"] == "skill_gaps"
    assert step["args"] == ({"role": role} if role else {})


@pytest.mark.parametrize(("question", "tool"), [
    ("Which hybrid jobs in Ottawa match me?", "search_jobs"),
    ("Why is the Insurance Data Analyst job a good fit?", "explain_match"),
    ("Am I a fit for the Full-Stack Developer job at Lakeside Learning Labs?", "explain_match"),  # not "learn"
    ("Does any posting mention Power BI dashboards?", "search_postings"),
    ("Which skills am I missing for my best jobs?", "skill_gaps"),
    ("Please mark the Data Analyst, Public Health job as applied", "update_application"),
])
def test_v2_leaves_other_questions_on_the_same_tool_as_v1(question, tool):
    assert first_tool(question, "1")["tool"] == tool
    assert first_tool(question, "2")["tool"] == tool


def test_v2_passes_no_role_when_the_phrase_names_none():
    assert first_tool("Which skills am I missing for my best jobs?", "2")["args"] == {}


@pytest.mark.parametrize(("question", "tool"), [
    ("What does the CAD Technician job pay?", "search_jobs"),
    ("What do I need to study to be ready for mechanical engineering jobs?", "search_jobs"),
    ("Which skills should I learn next to qualify for more data roles?", "skill_gaps"),
])
def test_v1_routing_is_unchanged(question, tool):
    """v1 keeps its recorded baseline, including the two known misses (prompts/CHANGELOG.md)."""
    step = first_tool(question, "1")
    assert step["tool"] == tool
    assert "role" not in step["args"]
    assert route_question(question)[0] == tool  # the default version is 1


@pytest.mark.parametrize(("question", "role"), [
    ("skills for more data roles", "data"),
    ("ready for mechanical engineering jobs", "mechanical engineering"),
    ("missing for my best jobs", None),
    ("what skill gaps do I have", None),
])
def test_role_from(question, role):
    assert role_from(question) == role


@pytest.mark.parametrize(("title", "role", "ok"), [
    ("Mechanical Engineer", "mechanical engineering", True),
    ("Mechanical Design Engineer", "mechanical engineering", True),
    ("Manufacturing Engineer", "mechanical engineering", False),
    ("Junior Data Scientist", "data", True),
    ("Business Intelligence Analyst", "data", False),
    ("Data Analyst", "", False),
])
def test_title_matches_role(title, role, ok):
    assert title_matches_role(title, role) is ok


def test_both_agent_prompt_versions_load_and_only_v2_teaches_tool_choice():
    v1, v2 = load("agent_system", 1), load("agent_system", 2)
    assert (v1.version, v2.version) == ("1", "2")
    assert "Choosing a tool" not in v1.system and "Choosing a tool" in v2.system
    assert v1.user_template == v2.user_template
