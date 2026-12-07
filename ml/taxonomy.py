"""Skill taxonomy: aliases -> canonical names, loaded from data/taxonomy/skills.csv."""

import csv
import re
from functools import lru_cache

from backend.app.config import REPO_ROOT

TAXONOMY_CSV = REPO_ROOT / "data" / "taxonomy" / "skills.csv"

# Skills that are also everyday English words ("you excel at", "a go-to person", "spring season", "a network
# node"). In free text they count only with context, see `_ambiguous_ok`. Each maps to the words that, right
# before or after it, say it is not the skill.
AMBIGUOUS_TERMS = {
    "go": r"-to\b|\s+(to|ahead|above|beyond|live|over|through|back|out|for it)\b",
    "excel": r"\s+at\b",
    "spring": r"\s+(season|semester|term|break|session|intake|hiring|event|cleaning|co-?op|intern(ship)?s?|"
              r"\d{2,4})\b",
    "rust": r"\s+(proofing|prevention|stains?|removal)\b",
    "swift": r"\s+(response|action|reply|turnaround|resolution)\b",
    "ruby": r"\s+(red|ring|wedding|anniversary)\b",
    "rails": r"\s+and (posts|guards)\b",
    "node": r"\s+of\b",
}
# A word next to an ambiguous term that says it is the skill (within two words before or after it).
SKILL_CUES = re.compile(r"\b(programming|programmer|language|languages|developers?|development|engineers?|"
                        r"frameworks?|backend|back-end|code|coding|spreadsheets?|pivot|vlookup|macros|formulas|"
                        r"microsoft|ms|office|boot|mvc|java|kotlin|js|javascript|typescript|npm|express|ios|"
                        r"xcode|cargo|golang)\b", re.I)
# Acronyms that are only the skill when written in capitals ("SAS", not "sas").
UPPERCASE_TERMS = {"sas"}
NEIGHBOUR_WINDOW = 60  # characters around an ambiguous term searched for another skill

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
def _patterns() -> list[tuple[re.Pattern, str, str]]:
    """(pattern, canonical, alias) for every alias, longest first."""
    patterns = []

    aliases = sorted(
        _load()[0].items(),
        key=lambda item: -len(item[0]),
    )

    for alias, canonical in aliases:
        if alias in AMBIGUOUS_TERMS:  # any case here; `_ambiguous_ok` decides from the context
            pattern = re.compile(rf"(?<![\w&.]){re.escape(alias)}(?![\w&+#]|\.\w)", re.IGNORECASE)
        elif alias in UPPERCASE_TERMS:
            pattern = re.compile(rf"(?<![\w&]){re.escape(alias.upper())}(?![\w&+#])")
        elif len(alias) <= 2:
            pattern = re.compile(
                rf"(?<![\w&]){re.escape(alias.upper())}(?![\w&+#])"
            )
        else:
            pattern = re.compile(
                rf"(?<![\w]){re.escape(alias)}(?![\w+#])",
                re.IGNORECASE,
            )

        patterns.append((pattern, canonical, alias))

    return patterns


def _sentence_start(text: str, start: int) -> bool:
    """True when nothing but a sentence end or a list bullet comes before `start`."""
    before = text[:start].rstrip()
    return not before or before[-1] in ".!?-*\u2022"


def _ambiguous_ok(text: str, start: int, end: int, alias: str, others: list[tuple[int, int]]) -> bool:
    """Whether an everyday-word skill (AMBIGUOUS_TERMS) is meant as the skill here. In order:
    a "not the skill" word after it ("go-to", "excel at", "spring season") says no; a cue word within two words
    ("Go programming", "Node developer", "Excel spreadsheets") says yes; lower case says no; capitalised in the
    middle of a sentence ("experience with Excel") says yes; a list item that is only the skill ("Excel (advanced)")
    says yes; capitalised at the start of a sentence, where every word is capitalised, needs another skill within
    NEIGHBOUR_WINDOW characters ("Excel and SQL")."""
    if re.match(AMBIGUOUS_TERMS[alias], text[end:], re.I):
        return False
    near = " ".join(text[:start].split()[-2:] + text[end:].split()[:2])
    if SKILL_CUES.search(near):
        return True
    word = text[start:end]
    if word.islower():
        return False
    if not _sentence_start(text, start):
        return True
    if not text[:start].strip(" -*\u2022") and re.fullmatch(r"(\([^)]*\))?[.,;]?", text[end:].strip()):
        return True  # a list item that is only the skill, maybe with a level: "Excel (advanced)"
    return any(s < end + NEIGHBOUR_WINDOW and e > start - NEIGHBOUR_WINDOW for s, e in others)


def find_skills(text: str) -> list[str]:
    """Extract unique skills in their order of appearance."""
    text = re.sub(r"\s+", " ", text.strip())

    plain = []
    ambiguous = []

    for pattern, canonical, alias in _patterns():
        for match in pattern.finditer(text):
            item = (match.start(), match.end(), canonical)
            (ambiguous if alias in AMBIGUOUS_TERMS else plain).append((*item, alias))

    # Everyday-word skills count only with context; the plain skills and the other ambiguous ones are the
    # neighbours that can give it.
    spans = [(s, e) for s, e, _, _ in plain + ambiguous]
    matches = [(s, e, c) for s, e, c, _ in plain]
    matches += [(s, e, c) for s, e, c, alias in ambiguous
                if _ambiguous_ok(text, s, e, alias, [x for x in spans if x != (s, e)])]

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

