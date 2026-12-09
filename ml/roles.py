"""Adjacent-role suggestions from the role taxonomy (data/taxonomy/roles.csv), plus title matching.

Pure and deterministic: the same skills and titles always give the same roles, offline, with no model. A role is
suggested when the user's confirmed skills overlap its core skills, or when it sits next to a title the user
already has (target or past role). Roles the user already has, or dismissed, never come back.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache

from backend.app.config import REPO_ROOT
from ml.taxonomy import canonical_set

ROLES_CSV = REPO_ROOT / "data" / "taxonomy" / "roles.csv"
MAX_SUGGESTIONS = 6
MIN_SUGGESTIONS = 3
ADJACENT_BONUS = 2  # being next to a title the user has counts like two shared skills
_SMALL_WORDS = {"and", "of", "the", "for", "in", "a", "an", "to"}


@dataclass(frozen=True)
class Role:
    title: str
    category: str
    skills: frozenset[str]
    adjacent: tuple[str, ...]


@dataclass(frozen=True)
class RoleSuggestion:
    title: str
    why: str  # one plain line the UI shows under the chip
    score: int


def title_words(title: str) -> set[str]:
    """Content words of a title, lower case ("Data Analyst (Ottawa)" -> {"data", "analyst", "ottawa"})."""
    return {w for w in re.findall(r"[a-z0-9+#&]+", title.lower()) if w not in _SMALL_WORDS}


def title_matches(target: str, posting_title: str) -> bool:
    """A posting is "like" a target title when it contains every word of the target."""
    words = title_words(target)
    return bool(words) and words <= title_words(posting_title)


def title_key(title: str) -> str:
    """The form two titles are compared and stored in: lower case, single spaces."""
    return " ".join(title.lower().split())


@lru_cache
def load_roles() -> tuple[Role, ...]:
    with open(ROLES_CSV, encoding="utf-8") as f:
        return tuple(Role(title=r["title"].strip(), category=r["category"].strip(),
                          skills=frozenset(canonical_set(r["skills"].split("|"))),
                          adjacent=tuple(a.strip() for a in r["adjacent"].split("|") if a.strip()))
                     for r in csv.DictReader(f))


def covered(role_title: str, titles: list[str]) -> bool:
    """True when the user already has this role: one title contains every word of the other."""
    return any(title_matches(role_title, t) or title_matches(t, role_title) for t in titles if t.strip())


def suggest_roles(skills: list[str], known_titles: list[str], excluded: list[str] = (),
                  limit: int = MAX_SUGGESTIONS) -> list[RoleSuggestion]:
    """Up to `limit` roles from the taxonomy the user has not listed, best first.

    `skills`: confirmed skill values (any alias); `known_titles`: target titles and past roles (never suggested,
    and their neighbours get a bonus); `excluded`: titles already suggested, accepted or dismissed (never
    suggested again). A role needs two points (two shared skills, or one adjacency); when that leaves fewer than
    MIN_SUGGESTIONS, roles with one shared skill fill up to it.
    """
    have = canonical_set(list(skills))
    roles = load_roles()
    known_roles = [r for r in roles if covered(r.title, known_titles)]
    neighbours: dict[str, str] = {}
    for r in known_roles:
        for a in r.adjacent:
            neighbours.setdefault(title_key(a), r.title)
    skip = [*known_titles, *excluded]
    scored: list[tuple[int, int, RoleSuggestion]] = []
    for r in roles:
        if covered(r.title, skip):
            continue
        shared = sorted(have & r.skills)
        near = neighbours.get(title_key(r.title))
        score = len(shared) + (ADJACENT_BONUS if near else 0)
        if score < 1:
            continue
        parts = []
        if near:
            parts.append(f"Close to {near}.")
        if shared:
            parts.append(f"Uses your {', '.join(shared[:3])}.")
        scored.append((score, len(shared), RoleSuggestion(title=r.title, why=" ".join(parts), score=score)))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2].title))
    strong = [s for score, _, s in scored if score >= 2]
    if len(strong) < MIN_SUGGESTIONS:
        strong += [s for score, _, s in scored if score < 2][:MIN_SUGGESTIONS - len(strong)]
    return strong[:limit]
