"""Skill taxonomy: aliases -> canonical names, loaded from data/taxonomy/skills.csv."""

import csv
import re
from functools import lru_cache

from backend.app.config import REPO_ROOT

TAXONOMY_CSV = REPO_ROOT / "data" / "taxonomy" / "skills.csv"

CASE_SENSITIVE_TERMS = {
    "go": "Go",
    "rust": "Rust",
    "swift": "Swift",
    "ruby": "Ruby",
}

def _normalize(text: str) -> str:
    """Normalize whitespace and letter case."""
    return re.sub(r"\s+", " ", text.strip().lower())


@lru_cache
def _load() -> tuple[dict[str, str], dict[str, str]]:
    """Load taxonomy and reject conflicting aliases."""
    alias_to_canonical = {}
    category = {}

    with open(TAXONOMY_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            canonical = _normalize(row["canonical"])
            category[canonical] = row["category"].strip()

            aliases = [canonical, *row["aliases"].split("|")]

            for alias in aliases:
                key = _normalize(alias)

                if not key:
                    continue

                existing = alias_to_canonical.get(key)

                if existing is not None and existing != canonical:
                    raise ValueError(
                        f"Taxonomy alias collision: {key!r} maps to "
                        f"{existing!r} and {canonical!r}"
                    )

                alias_to_canonical[key] = canonical

    return alias_to_canonical, category


def canonicalize(skill: str) -> str:
    """Return the canonical name of a skill."""
    key = _normalize(skill)
    return _load()[0].get(key, key)


def canonical_set(skills: list[str]) -> set[str]:
    return {canonicalize(s) for s in skills if s and s.strip()}


def category_of(skill: str) -> str | None:
    return _load()[1].get(canonicalize(skill))


@lru_cache
def _patterns() -> list[tuple[re.Pattern, str]]:
    """Compile skill patterns while preserving ambiguous terms."""
    patterns = []

    aliases = sorted(
        _load()[0].items(),
        key=lambda item: -len(item[0]),
    )

    for alias, canonical in aliases:
        if alias in CASE_SENSITIVE_TERMS:
            term = CASE_SENSITIVE_TERMS[alias]
            pattern = re.compile(
                rf"(?<![\w&]){re.escape(term)}(?![\w&+#])"
            )
        elif len(alias) <= 2:
            pattern = re.compile(
                rf"(?<![\w&]){re.escape(alias.upper())}(?![\w&+#])"
            )
        else:
            pattern = re.compile(
                rf"(?<![\w]){re.escape(alias)}(?![\w+#])",
                re.IGNORECASE,
            )

        patterns.append((pattern, canonical))

    return patterns


def find_skills(text: str) -> list[str]:
    """Extract unique skills in their order of appearance."""
    text = re.sub(r"\s+", " ", text.strip())

    matches = []

    for pattern, canonical in _patterns():
        for match in pattern.finditer(text):
            matches.append(
                (match.start(), match.end(), canonical)
            )

    # Prefer longer matches when text spans overlap.
    matches.sort(
        key=lambda item: (-(item[1] - item[0]), item[0])
    )

    selected = []

    for start, end, canonical in matches:
        overlaps = any(
            start < existing_end and end > existing_start
            for existing_start, existing_end, _ in selected
        )

        if not overlaps:
            selected.append((start, end, canonical))

    # Restore the original order of appearance.
    selected.sort(key=lambda item: item[0])

    # Remove repeated canonical skills while preserving order.
    return list(
        dict.fromkeys(
            canonical for _, _, canonical in selected
        )
    )


# A skill that shows a broader one: listing PyTorch or scikit-learn shows machine learning. Kept short on purpose:
# only frameworks whose whole purpose is the broader skill. Used by ml/scorers.py at the source skill's level.
IMPLIES = {"pytorch": "machine learning", "tensorflow": "machine learning", "keras": "machine learning",
           "scikit-learn": "machine learning", "deep learning": "machine learning"}


def with_implied(skills: set[str]) -> set[str]:
    """Canonical skills plus the broader ones they show (IMPLIES)."""
    return skills | {IMPLIES[s] for s in skills if s in IMPLIES}

