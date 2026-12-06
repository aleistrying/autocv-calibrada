"""Hard gates: PASS / FAIL / UNKNOWN per requirement. UNKNOWN never counts as FAIL.

Employer-side requirements (education, licence, language, authorization, status, posted window)
always gate. User-side preferences (location, work mode) only FAIL when the user marked them as
hard constraints; otherwise a mismatch is a PASS with an honest reason and a lower fit score.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ml.contracts import Gate, GateStatus, PostingView, ProfileView
from ml.qualifications import education_rank, licences_match

EDU_WORDS = {"diploma": "a college diploma", "bachelor": "a bachelor's degree", "master": "a master's degree",
             "phd": "a PhD"}

CANADIAN_CITIZENSHIP_FACTS = {
    "canadian citizen",
    "citizen of canada",
    "canadian citizenship",
}

CANADIAN_WORK_AUTHORIZATION_FACTS = {
    "permanent resident of canada",
    "canadian permanent resident",
    "authorized to work in canada",
    "legally authorized to work in canada",
    "eligible to work in canada",
}

NEGATIVE_CITIZENSHIP_FACTS = {
    "not a canadian citizen",
    "not a citizen of canada",
    "does not hold canadian citizenship",
}

NEGATIVE_WORK_AUTHORIZATION_FACTS = {
    "not authorized to work in canada",
    "not legally authorized to work in canada",
    "not eligible to work in canada",
}


def _quote(posting: PostingView, field: str) -> str | None:
    return posting.requirements.evidence.get(field)


def _city(value: str) -> str:
    return value.split(",")[0].strip().lower()

def _is_canada_wide_remote(posting: PostingView) -> bool:
    """Identify explicitly Canada-wide remote locations."""
    location = " ".join(
        (posting.location_text or "").lower().split()
    )

    return location in {
        "remote (canada)",
        "remote - canada",
        "remote canada",
        "canada (remote)",
        "canada - remote",
        "canada remote",
        "remote, canada",
        "canada, remote",
    }


def user_education_rank(profile: ProfileView) -> int | None:
    """Return the highest recognized education rank."""

    ranks = []

    for fact in profile.facts_of("education"):
        rank = education_rank(fact.value)

        if rank is not None:
            ranks.append(rank)

    if ranks:
        return max(ranks)

    return education_rank(profile.education_level)


def user_years(profile: ProfileView) -> float | None:
    years = [f.years for f in profile.facts_of("experience") if f.years is not None]
    return max(years) if years else None


def gate_status(posting: PostingView, now: datetime) -> Gate:
    deadline = posting.deadline
    if posting.status == "gone":
        return Gate(name="status", status="FAIL", reason="This posting is closed.")
    if deadline is not None and _aware(deadline) < now:
        return Gate(name="status", status="FAIL", reason="The application deadline has passed.")
    return Gate(name="status", status="PASS", reason="The posting is open.")


def gate_posted_window(profile: ProfileView, posting: PostingView, now: datetime) -> Gate:
    if posting.published_at is None:
        return Gate(name="posted_window", status="UNKNOWN", reason="We don't know when this was posted.")
    days = (now - _aware(posting.published_at)).days
    if days <= profile.posted_within_days:
        return Gate(name="posted_window", status="PASS", reason=f"Posted {max(days, 0)} days ago.")
    return Gate(name="posted_window", status="FAIL",
                reason=f"Posted {days} days ago, older than your {profile.posted_within_days}-day window.")


def gate_location(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate geographic compatibility without assuming remote eligibility."""
    hard = "location" in profile.hard_constraints
    quote = posting.location_text

    if posting.country is None:
        return Gate(
            name="location",
            status="UNKNOWN",
            reason="The job country is not confirmed.",
            posting_quote=quote,
        )

    if posting.country != "CA":
        return Gate(
            name="location",
            status="FAIL",
            reason="This job is outside Canada.",
            posting_quote=quote,
        )

    if posting.work_mode == "remote":
        if _is_canada_wide_remote(posting):
            return Gate(
                name="location",
                status="PASS",
                reason="Remote in Canada, so it works from any city.",
                posting_quote=quote,
            )

        return Gate(
            name="location",
            status="UNKNOWN",
            reason="Remote location restrictions need confirmation.",
            posting_quote=quote,
        )

    if not profile.locations:
        return Gate(
            name="location",
            status="PASS",
            reason="You haven't limited your cities.",
            posting_quote=quote,
        )

    if not posting.city:
        return Gate(
            name="location",
            status="UNKNOWN",
            reason="The posting doesn't specify a city.",
            posting_quote=quote,
        )

    wanted = {_city(city) for city in profile.locations}

    if _city(posting.city) in wanted:
        return Gate(
            name="location",
            status="PASS",
            reason=f"In {posting.city}, one of your cities.",
            posting_quote=quote,
        )

    if hard:
        return Gate(
            name="location",
            status="FAIL",
            reason=f"In {posting.city}; outside your required cities.",
            posting_quote=quote,
        )

    return Gate(
        name="location",
        status="PASS",
        reason=f"In {posting.city}, outside your preferred cities.",
        posting_quote=quote,
    )


def gate_work_mode(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate hard and soft work-mode preferences."""
    mode = posting.work_mode
    quote = _quote(posting, "work_mode")

    if mode == "unknown":
        return Gate(
            name="work_mode",
            status="UNKNOWN",
            reason="The posting doesn't specify the work mode.",
            posting_quote=quote,
        )

    if not profile.work_modes:
        return Gate(
            name="work_mode",
            status="PASS",
            reason="You haven't restricted your work modes.",
            posting_quote=quote,
        )

    if mode in profile.work_modes:
        return Gate(
            name="work_mode",
            status="PASS",
            reason=f"{mode.capitalize()} matches your preferences.",
            posting_quote=quote,
        )

    hard = "work_mode" in profile.hard_constraints
    status: GateStatus = "FAIL" if hard else "PASS"

    return Gate(
        name="work_mode",
        status=status,
        reason=f"{mode.capitalize()}; you prefer {', '.join(profile.work_modes)}.",
        posting_quote=quote,
    )


def gate_education(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate education without assuming experience equivalence."""
    req = posting.requirements
    quote = _quote(posting, "education_min")

    if req.education_min in (None, "none"):
        return Gate(
            name="education",
            status="PASS",
            reason="No degree requirement is specified.",
            posting_quote=quote,
        )

    need = education_rank(req.education_min)
    have = user_education_rank(profile)
    degree = EDU_WORDS[req.education_min]

    if have is not None and need is not None and have >= need:
        return Gate(
            name="education",
            status="PASS",
            reason=f"Asks for {degree}; you have it.",
            posting_quote=quote,
        )

    if req.education_equivalent_experience:
        return Gate(
            name="education",
            status="UNKNOWN",
            reason="Accepts equivalent experience; equivalence needs confirmation.",
            posting_quote=quote,
        )

    if have is None:
        return Gate(
            name="education",
            status="UNKNOWN",
            reason=f"Asks for {degree}; we don't know your education yet.",
            posting_quote=quote,
        )

    return Gate(
        name="education",
        status="FAIL",
        reason=f"Requires {degree}.",
        posting_quote=quote,
    )


def gate_licence(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate required professional qualifications."""
    required = posting.requirements.licences_required
    quote = _quote(posting, "licences_required")

    if not required:
        return Gate(
            name="licence",
            status="PASS",
            reason="No licence is required.",
            posting_quote=quote,
        )

    held = [
        fact.value
        for fact in profile.facts_of("licence")
        if fact.value.strip()
    ]

    missing = [
        licence
        for licence in required
        if not any(
            licences_match(licence, value)
            for value in held
        )
    ]

    if not missing:
        return Gate(
            name="licence",
            status="PASS",
            reason=f"You hold {', '.join(required)}.",
            posting_quote=quote,
        )

    return Gate(
        name="licence",
        status="UNKNOWN",
        reason=f"Needs your answer: do you hold {missing[0]}?",
        posting_quote=quote,
    )


def gate_language(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate required languages without assuming proficiency."""
    required = [
        lang.strip().lower()
        for lang in posting.requirements.languages_required
        if lang.strip()
    ]

    quote = _quote(posting, "languages_required")

    if not required:
        return Gate(
            name="language",
            status="PASS",
            reason="No extra language is required.",
            posting_quote=quote,
        )

    levels: dict[str, int | None] = {}

    for fact in profile.facts_of("language"):
        language = fact.value.strip().lower()

        if not language:
            continue

        level = fact.level

        if level not in (0, 1, 2, 3):
            level = None

        if language not in levels:
            levels[language] = level
        elif level is not None:
            previous = levels[language]

            if previous is None or level > previous:
                levels[language] = level

    weak = [
        lang
        for lang in required
        if levels.get(lang) in (0, 1)
    ]

    unknown = [
        lang
        for lang in required
        if levels.get(lang) is None
    ]

    if weak:
        return Gate(
            name="language",
            status="FAIL",
            reason=f"Your listed {weak[0].capitalize()} level is insufficient.",
            posting_quote=quote,
        )

    if unknown:
        return Gate(
            name="language",
            status="UNKNOWN",
            reason=f"Needs your answer: what is your {unknown[0].capitalize()} level?",
            posting_quote=quote,
        )

    return Gate(
        name="language",
        status="PASS",
        reason="You meet the required language levels.",
        posting_quote=quote,
    )

def _normalize_authorization(value: str) -> str:
    """Normalize authorization statements for exact matching."""
    return " ".join(
        value.strip().lower().rstrip(".").split()
    )

def gate_authorization(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate authorization without assuming legal eligibility."""
    text = _normalize_authorization(
        posting.requirements.work_authorization_text or ""
    )

    quote = _quote(posting, "work_authorization_text")

    def result(status: GateStatus, reason: str) -> Gate:
        return Gate(
            name="authorization",
            status=status,
            reason=reason,
            posting_quote=quote,
        )

    if not text:
        return result(
            "PASS",
            "No special work authorization is mentioned.",
        )

    if "clearance" in text:
        return result(
            "UNKNOWN",
            "Needs confirmation: can you obtain the required security clearance?",
        )

    held = {
        _normalize_authorization(fact.value)
        for fact in profile.facts_of("authorization")
        if fact.value.strip()
    }

    citizenship_requirements = {
        "must be a canadian citizen",
        "canadian citizenship required",
        "canadian citizenship is required",
        "must hold canadian citizenship",
        "must be a citizen of canada",
    }

    work_requirements = {
        "must be authorized to work in canada",
        "must be legally authorized to work in canada",
        "must be eligible to work in canada",
        "authorization to work in canada required",
        "legally authorized to work in canada",
    }

    if text in citizenship_requirements:
        positive = bool(held & CANADIAN_CITIZENSHIP_FACTS)
        negative = bool(held & NEGATIVE_CITIZENSHIP_FACTS)

        if positive and negative:
            return result(
                "UNKNOWN",
                "Conflicting citizenship information needs confirmation.",
            )

        if negative:
            return result(
                "FAIL",
                "Requires Canadian citizenship.",
            )

        if positive:
            return result(
                "PASS",
                "You have confirmed Canadian citizenship.",
            )

        return result(
            "UNKNOWN",
            "Needs confirmation: are you a Canadian citizen?",
        )

    if text in work_requirements:
        positive = bool(
            held & (
                CANADIAN_CITIZENSHIP_FACTS
                | CANADIAN_WORK_AUTHORIZATION_FACTS
            )
        )

        negative = bool(
            held & NEGATIVE_WORK_AUTHORIZATION_FACTS
        )

        if positive and negative:
            return result(
                "UNKNOWN",
                "Conflicting work authorization information needs confirmation.",
            )

        if negative:
            return result(
                "FAIL",
                "Requires authorization to work in Canada.",
            )

        if positive:
            return result(
                "PASS",
                "Your confirmed work authorization matches.",
            )

        return result(
            "UNKNOWN",
            "Needs confirmation: are you authorized to work in Canada?",
        )

    return result(
        "UNKNOWN",
        "The specific work authorization requirement needs confirmation.",
    )


def evaluate_gates(profile: ProfileView, posting: PostingView, now: datetime | None = None) -> list[Gate]:
    now = now or datetime.now(UTC)
    return [gate_location(profile, posting), gate_work_mode(profile, posting), gate_education(profile, posting),
            gate_licence(profile, posting), gate_language(profile, posting), gate_authorization(profile, posting),
            gate_posted_window(profile, posting, now), gate_status(posting, now)]


def eligibility(gates: list[Gate]) -> GateStatus:
    statuses = {g.status for g in gates}
    return "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
