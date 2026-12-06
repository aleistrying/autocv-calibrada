"""LLM extraction: CV facts (from REDACTED text only) and posting requirements."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ai.llm import complete_json
from ai.redact import redact
from ingest.contracts import Requirements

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


def extract_facts(cv_text: str, session: Session | None = None) -> tuple[list[CVFactDraft], dict[str, int]]:
    """Redact PII, then ask the LLM for facts. Returns (facts, redaction counts)."""
    redacted, counts = redact(cv_text[:MAX_CV_CHARS])
    result = complete_json("cv_extract", {"cv_text": redacted}, CVExtraction, purpose="extract_cv",
                           session=session)
    seen: set[tuple[str, str]] = set()
    facts = []
    for f in result.facts:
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
