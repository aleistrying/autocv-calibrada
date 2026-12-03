"""Skill taxonomy: aliases -> canonical names, loaded from data/taxonomy/skills.csv."""

import csv
import re
from functools import lru_cache

from backend.app.config import REPO_ROOT

TAXONOMY_CSV = REPO_ROOT / "data" / "taxonomy" / "skills.csv"


@lru_cache
def _load() -> tuple[dict[str, str], dict[str, str]]:
    alias_to_canonical: dict[str, str] = {}
    category: dict[str, str] = {}
    with open(TAXONOMY_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            canonical = row["canonical"].strip().lower()
            category[canonical] = row["category"].strip()
            alias_to_canonical[canonical] = canonical
            for alias in filter(None, (a.strip().lower() for a in row["aliases"].split("|"))):
                alias_to_canonical[alias] = canonical
    return alias_to_canonical, category


def canonicalize(skill: str) -> str:
    """Map an alias ("PowerBI", "sklearn") to its canonical name; unknown skills are lower-cased."""
    key = re.sub(r"\s+", " ", skill.strip().lower())
    return _load()[0].get(key, key)


def canonical_set(skills: list[str]) -> set[str]:
    return {canonicalize(s) for s in skills if s and s.strip()}


def category_of(skill: str) -> str | None:
    return _load()[1].get(canonicalize(skill))


@lru_cache
def _patterns() -> list[tuple[re.Pattern, str]]:
    pats = []
    for alias, canonical in sorted(_load()[0].items(), key=lambda kv: -len(kv[0])):
        if len(alias) <= 2:  # "r", "py": match the upper-case form only, as a whole word
            pats.append((re.compile(rf"(?<![\w&]){re.escape(alias.upper())}(?![\w&+#])"), canonical))
        else:
            pats.append((re.compile(rf"(?<![\w]){re.escape(alias)}(?![\w+#])", re.I), canonical))
    return pats


def find_skills(text: str) -> list[str]:
    """Canonical skills mentioned in free text, in first-seen order."""
    found: list[str] = []
    for pattern, canonical in _patterns():
        if canonical not in found and pattern.search(text):
            found.append(canonical)
    order = {c: (m.start() if (m := p.search(text)) else 0) for p, c in _patterns() if c in found}
    return sorted(found, key=lambda c: order.get(c, 0))
