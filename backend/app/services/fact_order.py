"""The order facts are shown in on the Profile page: most important to the profile first.

The rule, in plain words (also in docs/CONTRACTS.md, "Fact order"):

1. Groups, in this fixed order. Kinds a job can require as a must come first, because a missing one can
   hide a job: Experience, Education, Licences, Work permit, Languages. Then the kinds that only move
   the score: Skills, Domains.
2. Inside a group:
   a. facts more of the user's jobs ask for first (`match_uses`, counted by `count_match_uses`);
   b. current before expired (a `valid_until` in the past sinks to the bottom);
   c. more years first (the stated years, or the length of the start-end span);
   d. more recent first (the end date; an ongoing span counts as today);
   e. higher stated level first;
   f. then A to Z, so the order never changes between two loads.

Plain Python on purpose: the Profile page shows the same order to the user that this function returns,
and every step can be read off the page (the "in N jobs" note, the years, the dates).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from ingest.contracts import Requirements
from ml.taxonomy import canonical_set, canonicalize

KIND_ORDER = ["experience", "education", "licence", "authorization", "language", "skill", "domain"]
KIND_RANK = {k: i for i, k in enumerate(KIND_ORDER)}


def span_years(start: date | None, end: date | None, today: date) -> float | None:
    """Length of a start-end span in years (an open end counts up to today). None without a start."""
    if start is None:
        return None
    stop = end or today
    months = (stop.year - start.year) * 12 + (stop.month - start.month)
    return max(months, 0) / 12


def importance_key(fact, uses: int, today: date) -> tuple:
    """Sort key for one fact (anything with the Fact columns). Lower sorts first."""
    expired = fact.valid_until is not None and fact.valid_until < today
    years = fact.years if fact.years is not None else span_years(fact.start_date, fact.end_date, today)
    if fact.end_date is not None:
        recent = fact.end_date
    elif fact.start_date is not None:  # ongoing
        recent = today
    else:
        recent = date.min
    return (KIND_RANK.get(fact.kind, len(KIND_ORDER)), -uses, expired, -(years or 0.0), -recent.toordinal(),
            -(fact.level or 0), fact.value.lower())


def sort_facts(facts: Iterable, uses: dict[int, int], today: date | None = None) -> list:
    """Facts in Profile page order; `uses` maps fact id to its `count_match_uses` count (0 when missing)."""
    today = today or date.today()
    return sorted(facts, key=lambda f: importance_key(f, uses.get(f.id, 0), today))


def _asks_for(fact, req: Requirements) -> bool:
    """Does one job's requirements ask for this fact? Kind by kind, plain comparisons."""
    value = fact.value.lower().strip()
    if fact.kind == "skill":
        return canonicalize(fact.value) in canonical_set(req.must_skills + req.nice_skills)
    if fact.kind == "domain":
        return value in {d.lower() for d in req.domain}
    if fact.kind == "language":
        return value in {x.lower() for x in req.languages_required + req.languages_preferred}
    if fact.kind == "licence":
        return any(value in x.lower() or x.lower() in value for x in req.licences_required)
    if fact.kind == "education":
        return req.education_min is not None
    if fact.kind == "experience":
        return req.years_experience_min is not None
    if fact.kind == "authorization":
        return bool(req.work_authorization_text)
    return False


def count_match_uses(facts: Iterable, requirements: Iterable[dict | None]) -> dict[int, int]:
    """For each fact id, how many of the given jobs (their requirements JSON) ask for it."""
    reqs = [Requirements.model_validate(r) for r in requirements if r]
    facts = list(facts)
    return {f.id: sum(1 for r in reqs if _asks_for(f, r)) for f in facts}
