"""Suggested roles: the taxonomy mapper and the LLM reply validation."""

import pytest

from ai.llm import FakeProvider
from ai.roles import RoleIdea, clean, refine
from ml.roles import covered, load_roles, suggest_roles, title_key
from ml.taxonomy import _load


def _titles(suggestions):
    return [s.title for s in suggestions]


def test_role_taxonomy_uses_known_skills_and_titles():
    """Every skill in roles.csv is a canonical skill of skills.csv and every neighbour is a role in the file."""
    canonical = set(_load()[0].values())
    titles = {r.title for r in load_roles()}
    for role in load_roles():
        assert role.skills <= canonical, (role.title, role.skills - canonical)
        assert set(role.adjacent) <= titles, (role.title, set(role.adjacent) - titles)


@pytest.mark.parametrize(("skills", "known", "expected"), [
    (["SQL", "Power BI", "Excel", "Tableau"], ["Data Analyst"], {"BI Developer", "Reporting Analyst"}),
    (["python", "docker", "fastapi", "postgresql", "REST API"], ["Backend Developer"],
     {"Data Engineer", "Full Stack Developer", "DevOps Engineer"}),
    (["general ledger", "journal entries", "account reconciliation", "excel"], ["Staff Accountant"],
     {"Accounts Payable Specialist", "Bookkeeper"}),
])
def test_mapper_suggests_adjacent_roles_for_three_profiles(skills, known, expected):
    out = suggest_roles(skills, known)
    assert 3 <= len(out) <= 6
    assert expected <= set(_titles(out))
    assert all(s.why for s in out)


def test_mapper_never_repeats_a_title_the_user_has_or_dismissed():
    out = _titles(suggest_roles(["sql", "power bi", "excel"], ["Data Analyst", "bi developer"],
                                excluded=["Reporting Analyst"]))
    assert "Data Analyst" not in out and "BI Developer" not in out and "Reporting Analyst" not in out
    assert len({title_key(t) for t in out}) == len(out)  # no duplicates


def test_mapper_is_deterministic_and_works_without_titles():
    first = suggest_roles(["siem", "splunk", "incident response"], [])
    assert _titles(first) == _titles(suggest_roles(["siem", "splunk", "incident response"], []))
    assert "SOC Analyst" in _titles(first)
    assert suggest_roles([], []) == []  # nothing to go on: no guesses


def test_llm_ideas_are_validated_against_what_the_user_has():
    ideas = [RoleIdea(title="BI Developer", why="Power BI."), RoleIdea(title="bi  developer", why="dup"),
             RoleIdea(title="Data Analyst", why="already a target"), RoleIdea(title="<script>", why="bad shape"),
             RoleIdea(title="Reporting Analyst", why="dismissed"), RoleIdea(title="Analytics Engineer", why="ok")]
    out = clean(ideas, ["Data Analyst", "Reporting Analyst"])
    assert [i.title for i in out] == ["BI Developer", "Analytics Engineer"]


def test_llm_refine_on_the_fake_returns_the_candidates_and_falls_back_on_bad_json():
    ok = refine("{}", ["BI Developer", "Analytics Engineer"], ["Data Analyst"], provider=FakeProvider())
    assert [i.title for i in ok] == ["BI Developer", "Analytics Engineer"]
    broken = FakeProvider(script=["not json", "still not json"])
    assert refine("{}", ["BI Developer"], [], provider=broken) is None  # caller keeps the taxonomy rows
    only_listed = FakeProvider(script=['{"roles": [{"title": "Data Analyst", "why": "x"}]}'])
    assert refine("{}", ["BI Developer"], ["Data Analyst"], provider=only_listed) is None


def test_covered_matches_either_way():
    assert covered("Data Analyst", ["Junior Data Analyst"]) and covered("Junior Data Analyst", ["data analyst"])
    assert not covered("Data Engineer", ["Data Analyst"])
