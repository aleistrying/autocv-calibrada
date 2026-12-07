"""LLM extraction: CV facts (from REDACTED text only) and posting requirements."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ai.llm import complete_json
from ai.redact import redact
from ingest.contracts import Requirements
from ml.gates import GRAD_CERT, degree_levels

MAX_CV_CHARS = 30_000
MAX_POSTING_CHARS = 20_000


class CVFactDraft(BaseModel):
    kind: Literal["skill", "education", "experience", "domain", "language", "authorization", "licence"]
    value: str = Field(min_length=1, max_length=300)
    level: int | None = Field(default=None, ge=0, le=3)
    years: float | None = Field(default=None, ge=0, le=60)
    evidence_quote: str | None = None

    @field_validator("value")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class CVExtraction(BaseModel):
    facts: list[CVFactDraft] = []


def normalize_fact(fact: CVFactDraft) -> CVFactDraft:
    """A graduate certificate or postgraduate diploma is stored as "diploma", never "master" or "phd": models
    read "Graduate" as a graduate degree. The education gate ranks it on its own (ml/gates.py GRAD_CERT)."""
    if fact.kind == "education" and fact.value.lower() in ("master", "phd"):
        text = f"{fact.value} {fact.evidence_quote or ''}"
        quote_levels = degree_levels(fact.evidence_quote or "")
        if GRAD_CERT.search(text) and not quote_levels & {3, 4}:
            return fact.model_copy(update={"value": "diploma"})
    return fact


def extract_facts(cv_text: str, session: Session | None = None) -> tuple[list[CVFactDraft], dict[str, int]]:
    """Redact PII, then ask the LLM for facts. Returns (facts, redaction counts)."""
    redacted, counts = redact(cv_text[:MAX_CV_CHARS])
    result = complete_json("cv_extract", {"cv_text": redacted}, CVExtraction, purpose="extract_cv",
                           session=session)
    seen: set[tuple[str, str]] = set()
    facts = []
    for f in map(normalize_fact, result.facts):
        key = (f.kind, f.value.lower())
        if key not in seen:
            seen.add(key)
            facts.append(f)
    return facts, counts


def extract_requirements(posting_text: str, session: Session | None = None, provider=None) -> Requirements:
    """Structured requirements of a posting (the posting is wrapped as data inside <posting> tags).

    `provider` defaults to the configured one; the ingest retry passes one with a longer timeout."""
    return complete_json("job_extract", {"posting_text": posting_text[:MAX_POSTING_CHARS]}, Requirements,
                         purpose="extract_job", session=session, provider=provider)
