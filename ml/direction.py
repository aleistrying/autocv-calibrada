"""Direction fit (#39): is this job where the user wants to go? Target titles and the level they name.

The weighted fit measures "can I do this job?". Direction measures "is it the job I'm looking for?", from what
onboarding already stores: the target titles and the "what should rank first?" choice (`fit_focus`).
Every rule is one sentence:

1. No target titles: no direction, and the fit is exactly the weighted fit (nothing changes).
2. Title: the best similarity between the job title and any target title (`ml.scorers.title_preference`); a
   target title that names a level only counts for jobs within one level of it.
3. Level: the levels the target titles name (intern / co-op / junior = entry, senior / staff / lead = senior);
   a job title with no level word counts as mid. Same level 1.0, one level away 0.5, two levels away 0.
4. direction = 0.6 x title + 0.4 x level; title only when the target titles name no level.
5. fit = w x weighted fit + (1 - w) x direction, w = 0.8 / 0.6 / 0.4 for skills / mix / direction; no answer
   (fit_focus None) counts as skills.
6. Entry-only targets: a job whose title names a higher level (Staff, Senior, Lead, Manager, II, Intermediate)
   is not Strong and ranks after entry and unlabeled jobs (`above_target_level`).
7. Caps (never gates; the job stays visible): a job two levels above the level you target can't be Strong, and
   neither can a job whose title is unlike every target title.
"""

from __future__ import annotations

from ml.contracts import PostingView, ProfileView
from ml.gates import seniority

LEVELS = {"entry": 0, "mid": 1, "senior": 2}
NO_LEVEL = LEVELS["mid"]  # "Data Engineer", "Account Executive": a regular job, neither entry nor senior
# Share of the fit that stays the weighted (skill) fit, per onboarding answer. The rest is direction.
SKILL_WEIGHT = {"skills": 0.8, "mix": 0.6, "direction": 0.4}
DEFAULT_FOCUS = "skills"  # no answer yet: skill fit leads (owner's decision, 2026-12-07)
TITLE_SHARE = 0.6  # direction = TITLE_SHARE x title + (1 - TITLE_SHARE) x level
# Below this best-title similarity the job is "off target" (no role word in common, not close in meaning).
OFF_TARGET = 0.25
LEVEL_WORDS = {0: "intern / entry", 1: "mid", 2: "senior"}


def target_levels(titles: list[str]) -> set[int]:
    """The levels the target titles name; a target title with no level word names none."""
    return {LEVELS[level] for t in titles if (level := seniority(t))}


def posting_level(title: str) -> int:
    """The job's level from its title (ml.gates.seniority); no level word counts as mid."""
    level = seniority(title)
    return LEVELS[level] if level else NO_LEVEL


def level_match(targets: set[int], title: str) -> float | None:
    """1.0 at a level you target, 0.5 one level away, 0 two away; None when your targets name no level."""
    if not targets:
        return None
    gap = min(abs(posting_level(title) - t) for t in targets)
    return 1.0 - gap / 2


def title_match(profile: ProfileView, posting: PostingView) -> tuple[float, str] | None:
    """Best target title for this job, counting only target titles whose own level (if they name one) is within
    one level of the job's: "AI Intern" can't match "Staff Engineer, Secures AI" through the word AI alone."""
    from ml.scorers import title_preference  # ml.scorers imports this module

    if not profile.target_titles:
        return None
    level = posting_level(posting.title)
    usable = [t for t in profile.target_titles if not (named := target_levels([t])) or abs(min(named) - level) < 2]
    if not usable:
        return 0.0, "title unlike your target titles"
    return title_preference(profile.model_copy(update={"target_titles": usable}), posting)


def direction_fit(profile: ProfileView, posting: PostingView) -> tuple[float, str] | None:
    """(0..1 direction, plain words), or None when the user set no target titles."""
    title = title_match(profile, posting)
    if title is None:
        return None
    title_value, title_text = title
    level = level_match(target_levels(profile.target_titles), posting.title)
    if level is None:
        return title_value, title_text
    level_text = ("the level you're looking for" if level == 1.0
                  else f"{LEVEL_WORDS[posting_level(posting.title)]} level, not the one you're looking for")
    return TITLE_SHARE * title_value + (1 - TITLE_SHARE) * level, f"{title_text}; {level_text}"


def skill_weight(profile: ProfileView) -> float:
    """w in fit = w x weighted fit + (1 - w) x direction, from the onboarding answer (None = skills)."""
    return SKILL_WEIGHT[profile.fit_focus or DEFAULT_FOCUS]


def blend(profile: ProfileView, posting: PostingView, skill_fit: float) -> float:
    """The final weighted fit: unchanged without target titles, else the w / (1 - w) blend."""
    found = direction_fit(profile, posting)
    if found is None:
        return skill_fit
    w = skill_weight(profile)
    return w * skill_fit + (1 - w) * found[0]


def above_target_level(profile: ProfileView, posting: PostingView) -> bool:
    """True when every target title is entry level (intern / co-op / new grad) and the job's title names a
    higher one (Staff, Senior, Lead, Manager, II, Intermediate). Such a job ranks after entry and unlabeled ones."""
    targets = target_levels(profile.target_titles)
    return bool(targets) and max(targets) == LEVELS["entry"] and seniority(posting.title) in ("mid", "senior")


def strong_cap_reason(profile: ProfileView, posting: PostingView) -> str | None:
    """Why this job can't be Strong for this user's direction, or None. Only with target titles."""
    title = title_match(profile, posting)
    if title is None:
        return None
    targets = target_levels(profile.target_titles)
    if above_target_level(profile, posting):
        return f"Higher level than your {LEVEL_WORDS[0]} targets."
    if targets and posting_level(posting.title) - max(targets) >= 2:
        return f"Senior role; your targets are {LEVEL_WORDS[max(targets)]} level."
    if title[0] < OFF_TARGET:
        return "Not like your target titles."
    return None
