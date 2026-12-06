"""The faithfulness judge sees the posting fields the agent saw, and JUDGE_MODEL alone picks the judge's model.

On Claude Haiku the judge saw only `[id] title: quote` per source, so true claims read in a tool result ("these
jobs are hybrid") were unsupported: faithfulness 0.35, groundedness 0.00 (Sonnet as judge: 0.36, 0.00).
"""

import json

from ai.contracts import Source
from ai.judge import SYSTEM_FACTS, judge_faithfulness, source_context
from ai.llm import get_provider
from backend.app.config import get_settings


def src(pid, title="Data Analyst - Rideau Health", quote="You have 3 of 3 must-have skills"):
    return Source(kind="posting", id=pid, title=title, quote=quote)


def fields(line: str) -> dict:
    return json.loads(line[line.index("{"):])


def test_search_jobs_fields_reach_the_judge():
    data = {"items": [{"posting_id": 5, "title": "Data Analyst", "company": "Rideau Health", "city": "Ottawa",
                       "work_mode": "hybrid", "fit": 0.97, "fit_label": "strong", "eligibility": "PASS"},
                      {"posting_id": 9, "title": "Other", "company": "X", "city": "Toronto", "work_mode": "onsite",
                       "fit": 0.5, "fit_label": "possible", "eligibility": "PASS"}], "checked_count": 30}
    lines = source_context([src(5)], [("search_jobs", data)])
    assert lines[0].startswith('[5] Data Analyst - Rideau Health: "You have 3 of 3 must-have skills" {')
    f = fields(lines[0])
    assert f["city"] == "Ottawa" and f["work_mode"] == "hybrid" and f["fit_label"] == "strong" and f["fit"] == 0.97
    assert "Toronto" not in lines[0]  # only the cited posting's own fields
    assert lines[1] == '[tool search_jobs] {"checked_count": 30}'


def test_explain_match_keeps_empty_missing_skills_and_adds_no_tool_line():
    data = {"posting_id": 22, "title": "Insurance Data Analyst", "company": "Bluewater", "fit": 0.86,
            "fit_label": "strong", "eligibility": "PASS", "reasons": [{"text": "Remote in Canada"}],
            "missing_skills": [], "gates": []}
    lines = source_context([src(22, "Insurance Data Analyst - Bluewater", "Experience with SQL")],
                           [("explain_match", data)])
    assert len(lines) == 1
    f = fields(lines[0])
    assert f["missing_skills"] == [] and f["gates"] == [] and f["reasons"] == [{"text": "Remote in Canada"}]


def test_skill_gaps_items_and_the_checked_postings_reach_the_judge():
    data = {"items": [{"skill": "lean manufacturing", "job_count": 1, "required_count": 0, "nice_count": 1,
                       "posting_ids": [13], "titles": ["Mechanical Engineer"]}],
            "posting_ids": [13, 14], "role": "mechanical engineering"}
    lines = source_context([src(13, "Mechanical Engineer - Lakeshore", "Lean manufacturing is an asset")],
                           [("skill_gaps", data)])
    assert fields(lines[0])["skill_gaps"] == [{"skill": "lean manufacturing", "required_count": 0, "nice_count": 1,
                                              "job_count": 1, "titles": ["Mechanical Engineer"]}]
    # Posting 14 was checked and had no gap: only this line says so.
    assert fields(lines[1]) == {"posting_ids": [13, 14], "role": "mechanical engineering"}


def test_a_source_no_tool_described_keeps_the_old_format():
    assert source_context([src(7, "T - C", "q")], []) == ['[7] T - C: "q"']


def test_fake_judge_supports_a_work_mode_claim_only_with_the_fields(clean_db):
    """The finding in one case: "hybrid" is true, but only the tool fields say so."""
    data = {"items": [{"posting_id": 5, "title": "Data Analyst", "company": "Rideau Health", "city": "Ottawa",
                       "work_mode": "hybrid", "fit": 0.97, "fit_label": "strong", "eligibility": "PASS"}]}
    answer = "It is hybrid in Ottawa and a strong fit."
    blind = judge_faithfulness("Which hybrid jobs?", answer, ["[5] Data Analyst - Rideau Health: You have 3 skills"])
    seeing = judge_faithfulness("Which hybrid jobs?", answer,
                                source_context([src(5)], [("search_jobs", data)]) + [SYSTEM_FACTS])
    assert blind.faithfulness == 0.0 and seeing.faithfulness == 1.0


def test_judge_model_alone_keeps_the_main_provider(monkeypatch):
    def provider(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        get_provider.cache_clear()
        return get_provider("judge")

    try:
        same = provider(LLM_PROVIDER="fake", LLM_MODEL="", JUDGE_PROVIDER="", JUDGE_MODEL="")
        assert same.name == "fake"
        other = provider(LLM_PROVIDER="openai_compat", LLM_BASE_URL="http://localhost:9", LLM_MODEL="gen-model",
                         JUDGE_MODEL="judge-model")
        assert (other.name, other.model) == ("openai_compat", "judge-model")
        assert get_provider().model == "gen-model"  # the generator is unchanged
        default = provider(JUDGE_MODEL="")
        assert default.model == "gen-model"  # both judge settings empty: the judge is the generator
    finally:
        for k in ("LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "JUDGE_PROVIDER", "JUDGE_MODEL"):
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setenv("LLM_PROVIDER", "fake")
        monkeypatch.setenv("LLM_MODEL", "")
        monkeypatch.setenv("JUDGE_PROVIDER", "")
        monkeypatch.setenv("JUDGE_MODEL", "")
        get_settings.cache_clear()
        get_provider.cache_clear()
