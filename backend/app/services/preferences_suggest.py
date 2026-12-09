"""Prefilled answers for the preferences onboarding (GET /v1/preferences/suggest).

People skip forms, so every onboarding step starts filled in. Each answer comes from, in order:
1. what the user already saved (their own choice always wins);
2. their confirmed facts (past job titles, skills);
3. the jobs in our catalog that use those skills (their titles and pay; their cities only as chips, the
   preselected city comes from the CV or the step asks).

Plain Python and deterministic: the same facts and catalog always give the same suggestions, and each one
carries a one-line `why` that the wizard shows next to it. No LLM, no network.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Fact, Posting, User
from backend.app.schemas import (
    FocusSuggestion,
    IntSuggestion,
    ListSuggestion,
    PreferencesSuggestOut,
    SuggestOption,
)
from backend.app.services.jobs import get_preferences
from ingest.contracts import Requirements
from ingest.normalize import parse_location
from ml.scorers import per_year
from ml.taxonomy import canonical_set

MAX_TITLE_CHIPS = 6
MAX_CITY_CHIPS = 4
DEFAULT_FEED_CAP = 10
ALL_MODES = ["onsite", "hybrid", "remote"]
# An experience "title" this generic is not a job title (the CV prompt uses it for overall years).
GENERIC_EXPERIENCE = {"professional experience", "experience", "work experience"}
_TITLE_CUT = re.compile(r"\s*(?:[,(|/]|\s-\s|\s–\s).*$")
_SMALL_WORDS = {"and", "of", "the", "for", "in", "a", "an", "to"}


def clean_title(title: str) -> str:
    """"Data Analyst, Public Health" -> "Data Analyst"; "Junior Developer (Python)" -> "Junior Developer"."""
    return _TITLE_CUT.sub("", title).strip() or title.strip()


def title_case(title: str) -> str:
    """"Data analyst" -> "Data Analyst", keeping words that already have capitals ("BI", "iOS") as they are."""
    return " ".join(w if (w in _SMALL_WORDS and i) or not w.islower() else w[:1].upper() + w[1:]
                    for i, w in enumerate(title.split()))


def _title_words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", title.lower()) if w not in _SMALL_WORDS}


def title_matches(target: str, posting_title: str) -> bool:
    """A posting is "like" a target title when it contains every word of the target."""
    words = _title_words(target)
    return bool(words) and words <= _title_words(posting_title)


def yearly_pay(p: Posting) -> float | None:
    """The middle of a posting's stated pay range, per year in CAD; None when it states none we can use."""
    if p.salary_currency not in (None, "CAD"):
        return None
    values = [v for v in (p.salary_min, p.salary_max) if v]
    if not values:
        return None
    mid = sum(values) / len(values)
    if p.salary_unit == "hour":
        return per_year(mid, "hour")
    if p.salary_unit == "year" or mid >= 20000:  # an unknown unit this large is a yearly salary
        return mid
    return None


def city_label(p: Posting) -> str | None:
    """\"City, Province\" for a posting; the city alone without a province; None without a city."""
    if not p.city:
        return None
    return f"{p.city}, {p.province}" if p.province else p.city


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _fitting_postings(postings: list[Posting], skills: set[str]) -> list[tuple[Posting, int]]:
    """Active jobs that ask for at least two of the user's skills (one if the user lists only one),
    most shared skills first."""
    need = 2 if len(skills) >= 2 else 1
    out = []
    for p in postings:
        req = Requirements.model_validate(p.requirements or {})
        shared = len(skills & canonical_set(req.must_skills + req.nice_skills))
        if skills and shared >= need:
            out.append((p, shared))
    return sorted(out, key=lambda x: (-x[1], x[0].id))


def suggest(session: Session, user: User) -> PreferencesSuggestOut:
    """Onboarding answers from saved preferences first, then confirmed facts and public postings that fit.

    May create the user's empty preferences row (get_preferences); the caller commits."""
    prefs = get_preferences(session, user)
    facts = session.scalars(select(Fact).where(Fact.user_id == user.id, Fact.confirmed.is_(True))
                            .order_by(Fact.id)).all()
    skills = canonical_set([f.value for f in facts if f.kind == "skill"])
    # Only the shared catalog (never another user's private "Check a job" postings).
    postings = session.scalars(select(Posting).where(Posting.status == "active", Posting.scope == "public")
                               .order_by(Posting.id)).all()
    fitting = _fitting_postings(postings, skills)

    titles = _suggest_titles(prefs.target_titles, facts, fitting)
    locations = _suggest_locations(prefs.locations, facts, fitting)
    return PreferencesSuggestOut(
        target_titles=titles,
        fit_focus=FocusSuggestion(value=prefs.fit_focus or "skills",
                                  why="Your saved choice." if prefs.fit_focus
                                  else "We start with your strongest skills. Pick a mix to lean toward your targets."),
        locations=locations,
        work_modes=ListSuggestion(
            value=list(prefs.work_modes) or ALL_MODES,
            why="Your saved work modes." if prefs.work_modes else "Open to all three. Narrow it if you like."),
        hard_constraints=ListSuggestion(
            value=list(prefs.hard_constraints),
            why="Your saved choice." if prefs.hard_constraints else "Nice to have: other places still show, lower."),
        min_salary_cad=_suggest_salary(prefs.min_salary_cad, titles.value, locations.value, postings),
        feed_cap=IntSuggestion(value=prefs.feed_cap or DEFAULT_FEED_CAP, options=[5, 10, 20],
                               why="A short list you can read in a few minutes."),
    )


def _suggest_titles(saved: list[str], facts: list[Fact], fitting: list[tuple[Posting, int]]) -> ListSuggestion:
    options: list[SuggestOption] = []

    def add(value: str, why: str) -> None:
        if value and all(o.value.lower() != value.lower() for o in options):
            options.append(SuggestOption(value=value, why=why))

    for t in saved:
        add(t, "You saved it.")
    for f in facts:
        if f.kind == "experience" and f.value.lower() not in GENERIC_EXPERIENCE:
            add(title_case(clean_title(f.value)), "A past role on your CV.")
    counts: Counter[str] = Counter()
    for p, shared in fitting:
        counts[clean_title(p.title)] += shared  # weighted by how many of the user's skills the job uses
    for title, _ in counts.most_common():
        n = sum(1 for p, _ in fitting if clean_title(p.title) == title)
        add(title, f"{_plural(n, 'job')} here use your skills.")
    options = options[:MAX_TITLE_CHIPS]
    if saved:
        value, why = list(saved), "Your saved titles."
    else:
        value = [o.value for o in options[:2]]
        why = "From your CV and the jobs that use your skills." if value else "Add the job titles you want."
    return ListSuggestion(value=value, why=why, options=options)


def _cv_cities(facts: list[Fact]) -> list[str]:
    """Cities the CV names in its quotes ("Mechanical Engineer | Toronto, ON"), most often named first.
    There is no location fact kind, so the quotes are the only place the user's own city can come from."""
    counts: Counter[str] = Counter()
    for f in facts:
        city, province, _ = parse_location(f.evidence_quote)
        if city:
            counts[f"{city}, {province}" if province else city] += 1
    return [c for c, _ in counts.most_common()]


def _suggest_locations(saved: list[str], facts: list[Fact], fitting: list[tuple[Posting, int]]) -> ListSuggestion:
    """Saved cities, else the city the CV names. Never a city guessed from where the jobs are: that set Ottawa
    for a Toronto CV. The job cities stay as chips to tap, and with no city on the CV the step asks."""
    options = [SuggestOption(value=c, why="You saved it.") for c in saved]

    def add(value: str, why: str) -> None:
        if len(options) < MAX_CITY_CHIPS and all(o.value.lower() != value.lower() for o in options):
            options.append(SuggestOption(value=value, why=why))

    cv = _cv_cities(facts)
    for city in cv[:1]:
        add(city, "Named on your CV.")
    counts = Counter(c for p, _ in fitting if (c := city_label(p)))
    for city, n in counts.most_common():
        add(city, f"{_plural(n, 'job')} that use your skills.")
    if saved:
        return ListSuggestion(value=list(saved), why="Your saved cities.", options=options)
    if cv:
        return ListSuggestion(value=cv[:1], why="The city on your CV.", options=options)
    return ListSuggestion(value=[], why="Your CV names no city. Pick where you can work.", options=options)


def _pay_why(n: int, scope: str) -> str:
    """The reason line under the pay suggestion. "Median" only reads right from 3 jobs up."""
    if n == 1:
        return f"Pay of the one job like yours {scope}."
    if n == 2:
        return f"Average pay of the 2 jobs like yours {scope}."
    return f"Median pay of {n} jobs like yours {scope}."


def _suggest_salary(saved: int | None, titles: list[str], cities: list[str],
                    postings: list[Posting]) -> IntSuggestion:
    """Median yearly pay of jobs like the target titles: in the user's cities first, then anywhere.
    Rounded down to the nearest 5,000; the options are 10,000 below and above it."""
    city_names = {c.split(",")[0].strip().lower() for c in cities}
    like = [p for p in postings if any(title_matches(t, p.title) for t in titles)]
    for scope, pool in (("in " + ", ".join(sorted(c.split(",")[0] for c in cities)),
                         [p for p in like if (p.city or "").lower() in city_names]),
                        ("in all cities", like)):
        pays = [y for p in pool if (y := yearly_pay(p))]
        if pays:
            median = int(statistics.median(pays) // 5000 * 5000)
            options = [v for v in (median - 10000, median, median + 10000) if v > 0]
            why = _pay_why(len(pays), scope)
            if saved:
                return IntSuggestion(value=saved, why=f"Your saved minimum. {why}", options=options)
            return IntSuggestion(value=median, why=why, options=options)
    if saved:
        return IntSuggestion(value=saved, why="Your saved minimum.")
    return IntSuggestion(value=None, why="No pay data for these jobs yet.")
