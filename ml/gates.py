"""Hard gates: PASS / FAIL / UNKNOWN per requirement. UNKNOWN never counts as FAIL.

Employer-side requirements (education, licence, language, authorization, status, posted window)
always gate. User-side preferences (location, work mode) only FAIL when the user marked them as
hard constraints; otherwise a mismatch is a PASS with an honest reason and a lower fit score.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from ml.contracts import Gate, GateStatus, PostingView, ProfileView

EDU_RANK = {"none": 0, "diploma": 1, "bachelor": 2, "master": 3, "phd": 4}
EDU_WORDS = {"diploma": "a college diploma", "bachelor": "a bachelor's degree", "master": "a master's degree",
             "phd": "a PhD"}
LICENCE_STOPWORDS = {"licence", "license", "certificate", "of", "qualification", "registration", "must", "hold",
                     "ontario", "the", "a", "an", "general", "intern"}


def _quote(posting: PostingView, field: str) -> str | None:
    return posting.requirements.evidence.get(field)


def _city(value: str) -> str:
    return value.split(",")[0].strip().lower()


def user_education_rank(profile: ProfileView) -> int | None:
    ranks = [EDU_RANK[f.value.lower()] for f in profile.facts_of("education") if f.value.lower() in EDU_RANK]
    if ranks:
        return max(ranks)
    if profile.education_level in EDU_RANK:
        return EDU_RANK[profile.education_level]
    return None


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
    hard = "location" in profile.hard_constraints
    if posting.country not in (None, "CA"):
        return Gate(name="location", status="FAIL", reason="This job is outside Canada.")
    if posting.work_mode == "remote":
        return Gate(name="location", status="PASS", reason="Remote in Canada, so it works from any city.",
                    posting_quote=posting.location_text)
    if not posting.city:
        return Gate(name="location", status="UNKNOWN", reason="The posting doesn't say where the job is.")
    if not profile.locations:
        return Gate(name="location", status="PASS", reason="You haven't limited your cities.")
    wanted = {_city(c) for c in profile.locations}
    if posting.city.lower() in wanted:
        return Gate(name="location", status="PASS", reason=f"In {posting.city}, one of your cities.",
                    posting_quote=posting.location_text)
    if hard:
        return Gate(name="location", status="FAIL",
                    reason=f"In {posting.city}; you only want {', '.join(sorted(c.title() for c in wanted))}.",
                    posting_quote=posting.location_text)
    return Gate(name="location", status="PASS", reason=f"In {posting.city}, outside your preferred cities.",
                posting_quote=posting.location_text)


def gate_work_mode(profile: ProfileView, posting: PostingView) -> Gate:
    if posting.work_mode == "unknown":
        return Gate(name="work_mode", status="UNKNOWN", reason="The posting doesn't say on-site, hybrid or remote.")
    if not profile.work_modes or posting.work_mode in profile.work_modes:
        return Gate(name="work_mode", status="PASS", reason=f"{posting.work_mode.capitalize()} suits you.")
    status: GateStatus = "FAIL" if "work_mode" in profile.hard_constraints else "PASS"
    return Gate(name="work_mode", status=status,
                reason=f"{posting.work_mode.capitalize()}; you prefer {', '.join(profile.work_modes)}.")


def gate_education(profile: ProfileView, posting: PostingView) -> Gate:
    req = posting.requirements
    quote = _quote(posting, "education_min")
    if req.education_min in (None, "none"):
        return Gate(name="education", status="PASS", reason="No degree is required.")
    need = EDU_RANK[req.education_min]
    have = user_education_rank(profile)
    if have is not None and have >= need:
        return Gate(name="education", status="PASS", reason=f"Asks for {EDU_WORDS[req.education_min]}; you have it.",
                    posting_quote=quote)
    if req.education_equivalent_experience:
        years = user_years(profile)
        if years is not None and years >= (req.years_experience_min or 0) + 2:
            return Gate(name="education", status="PASS",
                        reason="Accepts equivalent experience, and you have enough years.", posting_quote=quote)
        if years is None or have is None:
            return Gate(name="education", status="UNKNOWN",
                        reason="Accepts equivalent experience; tell us your years of experience.",
                        posting_quote=quote)
    if have is None:
        return Gate(name="education", status="UNKNOWN",
                    reason=f"Asks for {EDU_WORDS[req.education_min]}; we don't know your education yet.",
                    posting_quote=quote)
    return Gate(name="education", status="FAIL", reason=f"Requires {EDU_WORDS[req.education_min]}.",
                posting_quote=quote)


def _licence_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower().replace(".", "")) if t not in LICENCE_STOPWORDS}


def gate_licence(profile: ProfileView, posting: PostingView) -> Gate:
    required = posting.requirements.licences_required
    quote = _quote(posting, "licences_required")
    if not required:
        return Gate(name="licence", status="PASS", reason="No licence is required.")
    held = [_licence_tokens(f.value) for f in profile.facts_of("licence")]
    missing = [lic for lic in required if not any(_licence_tokens(lic) <= h for h in held if h)]
    if not missing:
        return Gate(name="licence", status="PASS", reason=f"You hold {', '.join(required)}.", posting_quote=quote)
    if not held:
        return Gate(name="licence", status="UNKNOWN", reason=f"Needs your answer: do you hold {missing[0]}?",
                    posting_quote=quote)
    return Gate(name="licence", status="FAIL", reason=f"Requires {missing[0]}.", posting_quote=quote)


def gate_language(profile: ProfileView, posting: PostingView) -> Gate:
    """Only REQUIRED languages gate. "French preferred" / "French is an asset" is never a gate."""
    required = [lang.lower() for lang in posting.requirements.languages_required]
    quote = _quote(posting, "languages_required")
    if not required:
        return Gate(name="language", status="PASS", reason="No extra language is required.")
    levels = {f.value.lower(): (f.level if f.level is not None else 2) for f in profile.facts_of("language")}
    unknown = [lang for lang in required if lang not in levels]
    weak = [lang for lang in required if lang in levels and levels[lang] < 2]
    if weak:
        return Gate(name="language", status="FAIL",
                    reason=f"Requires fluent {weak[0].capitalize()}; you listed a basic level.", posting_quote=quote)
    if unknown:
        return Gate(name="language", status="UNKNOWN",
                    reason=f"Needs your answer: do you speak {unknown[0].capitalize()}?", posting_quote=quote)
    return Gate(name="language", status="PASS", reason="You speak the required languages.", posting_quote=quote)


def gate_authorization(profile: ProfileView, posting: PostingView) -> Gate:
    text = (posting.requirements.work_authorization_text or "").lower()
    quote = _quote(posting, "work_authorization_text")
    if not text:
        return Gate(name="authorization", status="PASS", reason="No special work authorization is mentioned.")
    if "clearance" in text:
        return Gate(name="authorization", status="UNKNOWN",
                    reason="Needs your answer: can you obtain the security clearance?", posting_quote=quote)
    held = " ".join(f.value.lower() for f in profile.facts_of("authorization"))
    if not held:
        return Gate(name="authorization", status="UNKNOWN", reason="Needs your answer: are you eligible to work?",
                    posting_quote=quote)
    if "citizen" in text and "citizen" not in held:
        return Gate(name="authorization", status="FAIL", reason="Requires Canadian citizenship.", posting_quote=quote)
    return Gate(name="authorization", status="PASS", reason="Your work authorization fits.", posting_quote=quote)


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
