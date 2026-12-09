"""LLM-as-judge: label a (profile, posting) pair, or check that an answer is grounded in its sources."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from ai.llm import complete_json, get_provider
from ml.contracts import PostingView, ProfileView


class JudgeMatch(BaseModel):
    label: Literal["strong", "possible", "not"]
    rationale: str = ""


class Claim(BaseModel):
    claim: str
    supported: bool


class JudgeFaithfulness(BaseModel):
    claims: list[Claim] = []
    relevant: bool = False

    @property
    def faithfulness(self) -> float:
        """Supported claims / all claims (1.0 when the answer makes no factual claim)."""
        return sum(c.supported for c in self.claims) / len(self.claims) if self.claims else 1.0


class JudgeAnswer(BaseModel):
    grounded: bool
    rationale: str = ""


# Fields of a tool result that describe one posting; everything else (scores of the search, ids) is left out.
POSTING_FIELDS = ("company", "city", "work_mode", "fit", "fit_label", "eligibility", "reasons", "missing_skills",
                  "gates", "quote")
GAP_FIELDS = ("skill", "required_count", "nice_count", "job_count", "titles")
# What the agent's system prompt tells it about fit (agent_system: "Fit is not a hiring probability. Never promise
# interviews or offers."). The agent repeats it as a caveat; without it in the sources the judge calls that unsupported.
SYSTEM_FACTS = ("[system] Fit is a match score between the profile and the posting, not a hiring probability: "
                "it does not predict interviews, offers or being hired.")


def source_context(sources: list, tool_results: list[tuple[str, dict]]) -> list[str]:
    """One line per cited source with the posting fields the agent saw in its tool results.

    `sources` are the answer's cited Sources; `tool_results` are (tool name, result data) as the agent got them.
    Each line is `[id] title: "quote"` followed by the JSON of that posting's fields from every tool result
    (search_jobs items, search_postings hits, explain_match, and the skill_gaps items that name the posting).
    Then one `[tool NAME] {...}` line per tool result with its fields that describe the whole call, such as the
    posting ids skill_gaps checked (a checked job with no gap is not a cited source) or its role filter.
    Without these fields a judge sees only a title and one quote, so true statements the agent read in a tool
    result ("this job is hybrid", "fit 0.86", "posting 14 has no gap") look unsupported.
    """
    lines = []
    for s in sources:
        fields: dict = {}
        gaps: list[dict] = []
        for tool, data in tool_results:
            records = [data] + list(data.get("items") or []) + list(data.get("hits") or [])
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                if rec.get("posting_id") == s.id:
                    # Empty lists stay: "missing_skills": [] is what backs "no skills are missing".
                    fields.update({k: rec[k] for k in POSTING_FIELDS if k in rec and rec[k] not in (None, "")})
                elif tool == "skill_gaps" and s.id in (rec.get("posting_ids") or []) and rec.get("skill"):
                    gap = {k: rec[k] for k in GAP_FIELDS if k in rec}
                    if gap not in gaps:
                        gaps.append(gap)
        if gaps:
            fields["skill_gaps"] = gaps  # skills the user lacks that this posting asks for (required / nice)
        extra = f" {json.dumps(fields, ensure_ascii=False, default=str)}" if fields else ""
        lines.append(f'[{s.id}] {s.title}: "{s.quote}"{extra}')
    for tool, data in tool_results:
        if "posting_id" in data:  # explain_match: already on its source line
            continue
        call = {k: v for k, v in data.items() if k not in ("items", "hits")}
        if call:
            lines.append(f"[tool {tool}] {json.dumps(call, ensure_ascii=False, default=str)}")
    return lines


def judge_match(profile: ProfileView, posting: PostingView, session: Session | None = None) -> JudgeMatch:
    """LLM label for one (profile, posting) pair using the separate "judge" provider; sends fact values only."""
    prof = {"skills": [f.value for f in profile.facts_of("skill")],
            "education": [f.value for f in profile.facts_of("education")],
            "experience_years": max([f.years or 0 for f in profile.facts_of("experience")] or [0]),
            "licences": [f.value for f in profile.facts_of("licence")],
            "languages": {f.value: f.level for f in profile.facts_of("language")},
            "target_titles": profile.target_titles, "locations": profile.locations}
    post = {"title": posting.title, "location": posting.location_text, "work_mode": posting.work_mode,
            **posting.requirements.model_dump(exclude={"evidence"})}
    return complete_json("judge_match", {"profile": json.dumps(prof), "posting": json.dumps(post)}, JudgeMatch,
                         purpose="judge", session=session, provider=get_provider("judge"))


def judge_answer(question: str, answer: str, sources: list[str], session: Session | None = None) -> JudgeAnswer:
    return complete_json("judge_answer", {"question": question, "answer": answer, "sources": "\n".join(sources)},
                         JudgeAnswer, purpose="judge", session=session, provider=get_provider("judge"))


def judge_faithfulness(question: str, answer: str, sources: list[str],
                       session: Session | None = None) -> JudgeFaithfulness:
    """Claim-level check: which statements in the answer are backed by the sources, and is it on-topic."""
    return complete_json("judge_faithfulness", {"question": question, "answer": answer, "sources": "\n".join(sources)},
                         JudgeFaithfulness, purpose="judge", session=session, provider=get_provider("judge"))
