"""AI re-rank (beta, opt-in): an LLM judge re-orders the top of a user's feed. It never hides or labels a job.

The rules stay the source of truth: gates decide what is hidden, the weighted fit decides Strong / Possible.
This module only answers "in which order should these already-shown jobs be?". Four small pieces:

1. `profile_summary`: the confirmed facts and saved preferences as JSON, always through `ai.redact` (no evidence
   quotes, no CV text). Its sha256 is part of the cache key, so a profile edit means new judgments.
2. `posting_input`: title, company, place, the extracted requirements and a trimmed description.
3. `judge`: one `rerank_judge` call per job -> `RerankVerdict` (score 0-100, one-sentence reason, a quote).
   The quote must be copied from the posting; a reply that quotes something else, or stays invalid JSON after
   the LLM layer's one retry, is a failure (None) and that job keeps its rules position.
4. `ai_order`: judged jobs sorted by score (ties keep the rules order); a failed job stays in its rules slot.

The database cache, the server switch and the usage limits live in backend/app/services/rerank.py.
"""

from __future__ import annotations

import hashlib
import json
import re

from pydantic import BaseModel, Field

from ai.contracts import LLMError
from ai.llm import complete_json, get_provider
from ai.redact import redact
from ml.contracts import PostingView, ProfileView

PROMPT_NAME = "rerank_judge"
PURPOSE = "rerank"  # llm_calls.purpose
DESCRIPTION_CHARS = 2500  # the judge sees the start of the posting; requirements carry the rest
_SPACES = re.compile(r"\s+")


class RerankVerdict(BaseModel):
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=300)
    quote: str = Field(min_length=1, max_length=300)


def profile_summary(profile: ProfileView) -> str:
    """What the judge knows about the candidate: confirmed facts (no evidence quotes) + saved preferences,
    as sorted JSON, redacted. The same profile always gives the same text (it is hashed for the cache)."""
    data = {
        "skills": sorted(([f.value, f.level] for f in profile.facts_of("skill")), key=str),
        "education": sorted(f.value for f in profile.facts_of("education")),
        "experience": sorted(([f.value, f.years] for f in profile.facts_of("experience")), key=str),
        "licences": sorted(f.value for f in profile.facts_of("licence")),
        "languages": sorted(([f.value, f.level] for f in profile.facts_of("language")), key=str),
        "domains": sorted(f.value for f in profile.facts_of("domain")),
        "target_titles": profile.target_titles,
        "locations": profile.locations,
        "work_modes": profile.work_modes,
        "min_salary_cad": profile.min_salary_cad,
        "education_level": profile.education_level,
        "fit_focus": profile.fit_focus or "skills",
        "degree_strictness": profile.degree_strictness,
    }
    text, _counts = redact(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str))
    return text


def summary_hash(summary: str) -> str:
    return hashlib.sha256(summary.encode("utf-8")).hexdigest()


def _description(posting: PostingView) -> str:
    return posting.description[:DESCRIPTION_CHARS]


def posting_input(posting: PostingView) -> str:
    """The posting as the judge sees it. Requirements without their evidence quotes (the text is there)."""
    place = posting.location_text or ", ".join(x for x in (posting.city, posting.province) if x) or None
    data = {"title": posting.title, "company": posting.company, "location": place, "work_mode": posting.work_mode,
            "requirements": posting.requirements.model_dump(exclude={"evidence"}),
            "description": _description(posting)}
    return json.dumps(data, ensure_ascii=False)


def _norm(text: str) -> str:
    return _SPACES.sub(" ", text).strip().lower()


def quote_in_posting(quote: str, posting: PostingView) -> bool:
    """True when the quote was copied from what the judge saw (title or trimmed description), ignoring case and
    spacing. An invented quote means the reason can't be trusted either."""
    q = _norm(quote).strip(" .\"'")
    if len(q) < 3:
        return False
    return q in _norm(posting.title) or q in _norm(_description(posting))


def judge(summary: str, posting: PostingView, provider=None) -> RerankVerdict | None:
    """One judgment, or None when the judge failed (the job then keeps its rules position).

    Called from worker threads, so it never takes a database session: `complete_json` logs the call's metadata
    (never the prompt or the reply) with its own short session."""
    provider = provider or get_provider()
    try:
        verdict = complete_json(PROMPT_NAME, {"profile": summary, "posting": posting_input(posting)},
                                RerankVerdict, purpose=PURPOSE, provider=provider)
    except LLMError:
        return None
    return verdict if quote_in_posting(verdict.quote, posting) else None


def ai_order(rules_order: list, scores: dict) -> list:
    """Re-order `rules_order` (any hashable keys) by AI score, highest first.

    A key whose score is None or missing (the judge failed or was not asked) keeps its rules slot; the judged
    keys fill the other slots by score, ties in rules order. With no scores at all this is the rules order."""
    judged = sorted((k for k in rules_order if scores.get(k) is not None),
                    key=lambda k: (-scores[k], rules_order.index(k)))
    it = iter(judged)
    return [k if scores.get(k) is None else next(it) for k in rules_order]
