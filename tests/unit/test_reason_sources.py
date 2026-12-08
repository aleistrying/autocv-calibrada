"""Match reasons say where their words come from, and soft misses are worded the way the UI marks them.

Final pre-demo walk (2026-12-08): the drawer showed `Your CV · "Experience with SQL"`, a posting line labelled as
the CV; a work mode the user doesn't prefer showed a green "Pass"; and an entry-level title's years reason never
compared with the user's years. Synthetic data only.
"""

import re
from pathlib import Path

import pytest

from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import (
    RELOCATE_MISS,
    STRETCH_REASON,
    STUDENT_STRETCH_REASON,
    evaluate_gates,
    gate_experience,
    gate_location,
    gate_work_mode,
    is_soft_miss,
)
from ml.score import build_reasons

ROOT = Path(__file__).resolve().parents[2]
POSTING_LINE = "Experience with SQL"
CV_LINE = "Wrote SQL queries against a 40-table data warehouse every day for 4 years."


def _posting(title="Data Analyst", must=("sql",), years=None, mode="hybrid", city="Ottawa") -> PostingView:
    reqs = Requirements(must_skills=list(must), years_experience_min=years, evidence={"must_skills": POSTING_LINE})
    return PostingView(id=1, title=title, company="Example Co (fictional)", city=city, province="ON", country="CA",
                       work_mode=mode, location_text=f"{city}, ON", requirements=reqs)


def _profile(facts=(), **kwargs) -> ProfileView:
    kwargs.setdefault("locations", ["Ottawa, ON"])
    kwargs.setdefault("work_modes", ["hybrid", "remote"])
    return ProfileView(user_id=1, facts=list(facts), **kwargs)


def _skills_reason(profile: ProfileView, posting: PostingView):
    return next(r for r in build_reasons(profile, posting, evaluate_gates(profile, posting))
                if r.text.startswith("You have"))


# ------------------------------------------------------------------ skills reason: quote matches its source
def test_skills_reason_quotes_the_cv_line_when_a_fact_has_one():
    sql = FactView(id=1, kind="skill", value="SQL", level=3, years=4, evidence_quote=CV_LINE)
    r = _skills_reason(_profile([sql]), _posting())
    assert r.source == "cv" and r.quote == CV_LINE


def test_skills_reason_without_cv_evidence_is_labelled_posting():
    sql = FactView(id=1, kind="skill", value="SQL", level=3)  # typed by hand: no CV line
    r = _skills_reason(_profile([sql]), _posting())
    assert r.source == "posting" and r.quote == POSTING_LINE


def test_skills_reason_with_no_matched_skill_is_labelled_posting():
    other = FactView(id=1, kind="skill", value="Excel", level=3, evidence_quote="Built Excel reports.")
    r = _skills_reason(_profile([other]), _posting())
    assert r.text.startswith("You have 0 of 1") and r.source == "posting" and r.quote == POSTING_LINE


def test_skills_reason_takes_an_or_alternative_and_a_phrase_match():
    py = FactView(id=1, kind="skill", value="Python", level=3, evidence_quote="Python scripts for reporting.")
    assert _skills_reason(_profile([py]), _posting(must=("sql or python",))).quote == "Python scripts for reporting."
    exp = FactView(id=2, kind="experience", value="Inventory optimization analyst", years=3,
                   evidence_quote="Cut stock-outs by 20% with inventory optimization.")
    r = _skills_reason(_profile([exp]), _posting(must=("inventory optimization",)))
    assert r.source == "cv" and r.quote == "Cut stock-outs by 20% with inventory optimization."


def test_ana_seeded_sql_fact_gives_her_cv_line():
    """Ana's demo CV has an SQL fact with its own evidence line, so her drawer quotes it, not the posting."""
    import json
    rows = [json.loads(x) for x in (ROOT / "data/fixtures/facts.jsonl").read_text().splitlines() if x.strip()]
    sql = next(r for r in rows if r["user"] == "ana" and r["kind"] == "skill" and r["value"] == "sql")
    fact = FactView(id=1, kind="skill", value=sql["value"], level=sql["level"], evidence_quote=sql["evidence_quote"])
    r = _skills_reason(_profile([fact]), _posting())
    assert r.source == "cv" and r.quote == sql["evidence_quote"]


# ------------------------------------------------------------------ entry-level years compare with the user's
def _years(n):
    return [FactView(id=9, kind="experience", value="Reporting analyst", years=n)]


@pytest.mark.parametrize("facts, reason", [
    (_years(4), "Entry-level title; asks for 3+ years, you have 4."),
    (_years(3), "Entry-level title; asks for 3+ years, you have 3."),
    (_years(1), "Entry-level title; asks for 3+ years; an entry-level title never blocks."),
    ([], "Entry-level title; asks for 3+ years; an entry-level title never blocks."),
])
def test_entry_title_compares_stated_years(facts, reason):
    gate = gate_experience(_profile(facts), _posting("Junior Data Analyst", years=3))
    assert gate.status == "PASS" and gate.reason == reason


def test_entry_title_without_stated_years_is_unchanged():
    gate = gate_experience(_profile(_years(4)), _posting("Junior Data Analyst"))
    assert gate.status == "PASS" and gate.reason == "Entry-level role; no years of experience needed."


# ------------------------------------------------------------------ soft misses: the UI's words match ml.gates
def _frontend_lower_rule() -> re.Pattern:
    """The LOWER regex from frontend/src/format.ts, which marks a passing requirement "Ranked lower"."""
    source = (ROOT / "frontend/src/format.ts").read_text()
    body = re.search(r"const LOWER = /(.+)/i;", source).group(1)
    return re.compile(body, re.I)


def test_frontend_marks_every_soft_miss_and_no_plain_pass():
    lower = _frontend_lower_rule()
    soft = [
        gate_work_mode(_profile(), _posting(mode="onsite")),
        gate_location(_profile(locations=["Toronto, ON"]), _posting(city="Ottawa")),
        gate_location(_profile(locations=["Toronto, ON"], hard_constraints=["location"], open_to_relocate=True),
                      _posting(city="Ottawa")),
    ]
    assert [g.status for g in soft] == ["PASS"] * 3 and all(is_soft_miss(g) for g in soft)
    assert soft[2].reason == RELOCATE_MISS
    for text in [g.reason for g in soft] + [STRETCH_REASON, STUDENT_STRETCH_REASON]:
        assert lower.search(text), text
    plain = [gate_work_mode(_profile(), _posting(mode="hybrid")), gate_location(_profile(), _posting()),
             gate_experience(_profile(_years(4)), _posting("Junior Data Analyst", years=3))]
    for g in plain:
        assert g.status == "PASS" and not is_soft_miss(g) and not lower.search(g.reason), g.reason
