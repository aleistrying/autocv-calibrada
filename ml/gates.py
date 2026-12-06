"""Hard gates: PASS / FAIL / UNKNOWN per requirement. UNKNOWN never counts as FAIL.

Employer-side requirements (education, licence, language, authorization, status, posted window)
always gate. User-side preferences (location, work mode) only FAIL when the user marked them as
hard constraints; otherwise a mismatch is a PASS with an honest reason and a lower fit score.
"""

from __future__ import annotations

import re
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


def posted_days(posting: PostingView, now: datetime) -> int | None:
    return None if posting.published_at is None else (now - _aware(posting.published_at)).days


def gate_posted_window(profile: ProfileView, posting: PostingView, now: datetime) -> Gate:
    """Age of the posting. Old but still open is a PASS (the weighted fit takes a small freshness penalty,
    see ml/scorers.py FRESHNESS_PENALTY); only a posting that is no longer active fails here. Closed or
    deadline-passed postings also fail the `status` gate."""
    days = posted_days(posting, now)
    if days is None:
        return Gate(name="posted_window", status="UNKNOWN", reason="We don't know when this was posted.")
    if days <= profile.posted_within_days:
        return Gate(name="posted_window", status="PASS", reason=f"Posted {max(days, 0)} days ago.")
    if posting.status == "active":
        return Gate(name="posted_window", status="PASS", reason=f"Posted {days} days ago; still open.")
    return Gate(name="posted_window", status="FAIL",
                reason=f"Posted {days} days ago, older than your {profile.posted_within_days}-day window.")


# ------------------------------------------------------------------ seniority and years
# Seniority read from the posting title. Entry is checked first, so "Senior Intern" stays entry-level.
ENTRY_TITLE = re.compile(r"\b(intern|interns|internship|co-?op|new grads?|new graduate|junior|jr\.?|graduate|"
                         r"student|trainee|entry[- ]level)\b", re.I)
SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|principal|director|head of)\b|"
                          r"\bstaff (?:software |data |ml |machine learning |security |backend |frontend )?"
                          r"(?:engineer|developer|scientist)\b", re.I)
# "Lead" is senior only as a role word: at the end of the title or before a separator ("Tech Lead",
# "Team Lead - Payments"; not "Lead-Gen"), or right before a role noun ("Lead Engineer", "Lead Data Scientist").
# "Lead Generation Specialist" is neither.
LEAD_ROLE = re.compile(r"\blead\s*(?:$|[,(|/])|\blead\s+[–—-]|"
                       r"\blead\s+(?:[\w+#.]+\s+){0,2}(?:engineers?|developers?|scientists?|analysts?|architects?|"
                       r"designers?|programmers?|consultants?)\b", re.I)
# "Manager" is senior only when the title names a technical team being managed ("Engineering Manager",
# "Manager, Data Science") and no customer-facing word ("Account Manager", "Community Manager").
MANAGER = re.compile(r"\bmanager\b", re.I)
MANAGED_TEAM = re.compile(r"\b(engineering|software|development|data|analytics|data science|machine learning|ml|ai|"
                          r"it|technology|technical|infrastructure|platform|security|qa|quality assurance|devops)\b",
                          re.I)
CUSTOMER_FACING = re.compile(r"\b(account|accounts|community|social media|customer|client|sales|relationship|"
                             r"success|marketing|store|retail|office|property|case)\b", re.I)
SENIOR_LEVEL = re.compile(r"\b(III|IV|V|VI)\b|\b[3-9]\s*$|\bL[3-9]\b|"  # case-sensitive: roman numerals, L3
                          r"\b(?i:level)\s*-?\s*(?:[3-9]|III|IV|V|VI)\b")
MID_TITLE = re.compile(r"\bII\b|\b2\s*$|\bL2\b|\b(?i:level)\s*-?\s*(?:2|II)\b|\b(?i:intermediate|mid[- ]level)\b")
TITLE_YEARS = {"mid": 2.0, "senior": 5.0}  # assumed when the posting states no years (title only)


def _senior_manager(title: str) -> bool:
    """A people-management title over a technical team, not a customer-facing "X Manager"."""
    return bool(MANAGER.search(title) and MANAGED_TEAM.search(title) and not CUSTOMER_FACING.search(title))


def seniority(title: str) -> str | None:
    """Seniority from the title: entry, mid, senior, or None when the title does not say.

    Entry words win first, so "Senior Intern" and "Lead Intern" stay entry-level."""
    if ENTRY_TITLE.search(title):
        return "entry"
    if SENIOR_TITLE.search(title) or LEAD_ROLE.search(title) or _senior_manager(title) \
            or SENIOR_LEVEL.search(title):
        return "senior"
    if MID_TITLE.search(title):
        return "mid"
    return None


def required_years(posting: PostingView) -> tuple[float | None, bool]:
    """(years needed, stated in the posting?). Entry-level titles need none. Stated years win; otherwise a
    mid title assumes 2 and a senior title 5 (stated=False, so the title alone never FAILs)."""
    level = seniority(posting.title)
    if level == "entry":
        return None, False
    stated = posting.requirements.years_experience_min
    if stated:
        return float(stated), True
    return TITLE_YEARS.get(level or ""), False


def gate_experience(profile: ProfileView, posting: PostingView) -> Gate:
    """Years of experience vs what the posting asks (or its title implies). One gate, one reason.

    FAIL only when the posting STATES the years and the CV is short by 2 or more. UNKNOWN when we couldn't
    find the user's years and the role needs 3+ years or has a mid/senior title, or when only the title
    implies a gap of 2+. UNKNOWN here caps the label at "possible" (ml/score.py cap_label).
    """
    quote = _quote(posting, "years_experience_min")
    if seniority(posting.title) == "entry":
        return Gate(name="experience", status="PASS", reason="Entry-level role; no years of experience needed.",
                    posting_quote=quote)
    need, stated = required_years(posting)
    if need is None:
        return Gate(name="experience", status="PASS", reason="No years of experience are required.",
                    posting_quote=quote)
    have = user_years(profile)
    level = seniority(posting.title)
    if have is None:
        if need >= 3 or level in ("mid", "senior"):
            return Gate(name="experience", status="UNKNOWN",
                        reason=f"Needs {need:g}+ years; we couldn't find your years of experience on your CV",
                        posting_quote=quote)
        return Gate(name="experience", status="PASS", reason=f"Asks for {need:g}+ years.", posting_quote=quote)
    if need - have >= 2:
        if stated:
            return Gate(name="experience", status="FAIL", reason=f"Needs {need:g}+ years; your CV shows {have:g}.",
                        posting_quote=quote)
        return Gate(name="experience", status="UNKNOWN",
                    reason=f"A {level} title usually needs about {need:g} years; your CV shows {have:g}.",
                    posting_quote=quote)
    return Gate(name="experience", status="PASS", reason=f"Needs {need:g}+ years; your CV shows {have:g}.",
                posting_quote=quote)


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


# Education rules (lead's decision, 2026-12-06): a degree above the user's level lowers the fit, it does not
# block. It stays a hard FAIL only in two explicit cases: program-only postings, and regulated roles where the
# law requires the degree. The rules read the posting line the extractor quoted as evidence, so they work the
# same for the fake rules and for a real model.

# Preference default (a real setting needs a shared-contract change, see docs/PLAN.md): True means a job asking
# for a higher degree is still shown, lower down; False hides it (FAIL) as before.
SHOW_HIGHER_DEGREE_JOBS = True

# "Currently pursuing / enrolled in a master's or PhD": a rule about being a student, not a degree to hold.
STUDENT_STATUS = re.compile(r"\b(pursuing|enrolled|enrol?ment|current(ly)? (a )?(student|undergraduate|graduate|"
                            r"master'?s|ph\.?d)|returning to (school|studies))\b", re.I)
# Only students of one named program may apply ("only open to students in the X program").
PROGRAM_ONLY = re.compile(r"\b(only open to|open only to|restricted to|exclusively for)\b.{0,40}\b(students?|"
                          r"program|programme)\b", re.I)
# "Master's preferred", "a PhD is a plus": wanted, not required. A line that also says required/must is a must.
PREFERRED_ONLY = re.compile(r"\b(preferred|nice to have|an asset|is a plus|bonus|ideally|desirable)\b", re.I)
SAYS_REQUIRED = re.compile(r"\b(required|requires?|must|mandatory)\b", re.I)
# Regulated roles where the degree is a legal condition of the title (keep this list short and tested):
# nursing (BScN for an RN), law (JD/LLB for a lawyer), professional engineering (P.Eng.) and architecture
# (an accredited master's to register, even as an intern architect).
REGULATED_TITLE = re.compile(r"\b(registered nurse|nurse practitioner|rn|lawyer|barrister|solicitor|attorney|"
                             r"p\.? ?eng|professional engineer|(intern|licensed|registered) architect)\b|"
                             r"^architect$", re.I)  # not "Solutions/Software Architect": those are IT titles
# A profile education line like "MSc, expected 2027" or "BSc (in progress)" means the user is a student now.
STUDENT_FACT = re.compile(r"\b(expected|in progress|ongoing|currently|candidate|present)\b", re.I)
GAP_SUFFIX = "many still consider you."  # ends the reason of a let-through higher-degree job
HELD_WORDS = {0: "no degree", 1: "a diploma", 2: "a bachelor's", 3: "a master's", 4: "a PhD"}


def _is_student(profile: ProfileView) -> bool:
    return any(STUDENT_FACT.search(f"{f.value} {f.evidence_quote or ''}") for f in profile.facts_of("education"))


def education_gap(gate: Gate) -> bool:
    """True for an education gate that let a higher-degree job through: the scorer then takes
    EDUCATION_GAP_PENALTY off the fit instead of the job being blocked."""
    return gate.name == "education" and gate.status == "PASS" and gate.reason.endswith(GAP_SUFFIX)


def gate_education(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate education without assuming experience equivalence. A higher degree than the user's is a PASS
    with a reason and a lower fit; FAIL only for program-only postings and regulated roles."""
    req = posting.requirements
    quote = _quote(posting, "education_min")

    def result(status: GateStatus, reason: str) -> Gate:
        return Gate(name="education", status=status, reason=reason, posting_quote=quote)

    if req.education_min in (None, "none"):
        return result("PASS", "No degree requirement is specified.")

    line = quote or ""
    if PROGRAM_ONLY.search(line):
        if _is_student(profile):
            return result("UNKNOWN", "Only open to students of a named program: check that yours qualifies.")
        return result("FAIL", "Only open to students of a named program.")
    if STUDENT_STATUS.search(line):
        return result("UNKNOWN", "Asks for current students; ask the recruiter if graduates are considered.")

    need = education_rank(req.education_min)
    have = user_education_rank(profile)
    degree = EDU_WORDS[req.education_min]

    if have is not None and need is not None and have >= need:
        return result("PASS", f"Asks for {degree}; you have it.")

    if PREFERRED_ONLY.search(line) and not SAYS_REQUIRED.search(line):
        return result("PASS", f"Prefers {degree}; not required.")

    if req.education_equivalent_experience:
        return result("UNKNOWN", "Accepts equivalent experience; equivalence needs confirmation.")

    if have is None:
        return result("UNKNOWN", f"Asks for {degree}; we don't know your education yet.")

    if REGULATED_TITLE.search(posting.title) or not SHOW_HIGHER_DEGREE_JOBS:
        return result("FAIL", f"Requires {degree}.")

    held = HELD_WORDS.get(have, "less")
    return result("PASS", f"Asks for {degree.replace(' degree', '')}; you have {held}: {GAP_SUFFIX}")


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
            gate_posted_window(profile, posting, now), gate_status(posting, now), gate_experience(profile, posting)]


def eligibility(gates: list[Gate]) -> GateStatus:
    statuses = {g.status for g in gates}
    return "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
