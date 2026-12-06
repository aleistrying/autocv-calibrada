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


def judge_match(profile: ProfileView, posting: PostingView, session: Session | None = None) -> JudgeMatch:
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
