"""LLM refinement of "Roles you might also fit": re-ranks the taxonomy's candidates and may add a few more.

The model sees only the redacted profile summary (ai.rerank.profile_summary: confirmed facts and preferences, no CV
text, no evidence quotes), the taxonomy's candidates and the titles it must not repeat. Its reply is validated
twice: by the schema (complete_json), then here (title shape, no duplicates, nothing the user listed, dismissed or
was already offered). Any failure returns None and the caller keeps the taxonomy's suggestions.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.contracts import LLMError
from ai.llm import complete_json
from ml.roles import MAX_SUGGESTIONS, covered, title_key

PROMPT_NAME = "role_suggest"
PURPOSE = "role_suggest"  # llm_calls.purpose
_TITLE_SHAPE = re.compile(r"^[A-Za-z][A-Za-z0-9 &/+#().,'-]{1,79}$")


class RoleIdea(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    why: str = Field(min_length=1, max_length=200)


class RoleIdeas(BaseModel):
    roles: list[RoleIdea] = Field(max_length=12)


def clean(ideas: list[RoleIdea], skip: list[str], limit: int = MAX_SUGGESTIONS) -> list[RoleIdea]:
    """Keep well-formed titles the user does not have yet, once each, at most `limit`."""
    out: list[RoleIdea] = []
    for idea in ideas:
        title = " ".join(idea.title.split())
        if not _TITLE_SHAPE.match(title) or covered(title, skip):
            continue
        if any(title_key(o.title) == title_key(title) for o in out):
            continue
        out.append(RoleIdea(title=title, why=" ".join(idea.why.split())[:200]))
    return out[:limit]


def refine(summary: str, candidates: list[str], skip: list[str], session: Session | None = None,
           provider=None, limit: int = MAX_SUGGESTIONS) -> list[RoleIdea] | None:
    """Up to `limit` validated role ideas, or None when the model failed or offered nothing usable.

    `summary` must already be redacted (ai.rerank.profile_summary). Logs metadata only (llm_calls)."""
    values = {"profile": summary, "candidates": json.dumps(candidates), "listed": json.dumps(sorted(set(skip)))}
    try:
        reply = complete_json(PROMPT_NAME, values, RoleIdeas, purpose=PURPOSE, session=session, provider=provider)
    except LLMError:
        return None
    return clean(reply.roles, skip, limit) or None
