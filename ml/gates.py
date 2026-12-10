"""Hard gates: PASS / FAIL / UNKNOWN per requirement. UNKNOWN never counts as FAIL.

Employer-side requirements (education, licence, language, authorization, status, posted window)
always gate. User-side preferences (location, work mode) only FAIL when the user marked them as
hard constraints; otherwise a mismatch is a PASS with an honest reason and a lower fit score. A user open to
relocating (preferences.open_to_relocate / relocate_to) passes the location gate in the places they'd move to.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime

from backend.app.shared import as_utc
from ingest.normalize import CITY_PROVINCE, PROVINCES
from ml.contracts import Gate, GateStatus, PostingView, ProfileView
from ml.qualifications import education_rank, licence_label, licences_match, normalize_language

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


# Boilerplate that only asks for the right to work, no sponsorship, or to be based in Canada (English or French).
# A user who says they are authorized to work in Canada meets it.
GENERIC_RIGHT_TO_WORK = re.compile(r"right to work|eligib(le|ility) to work|authori[sz](ed|ation) to work|"
                                   r"sponsorship|(based|reside|residing|located) in canada|"
                                   r"canada[- ]based|bas[ée]e? au canada", re.I)
# Not generic: citizenship, a US status, one province, or a clearance stay questions for the user.
NOT_GENERIC = re.compile(r"citizen|u\.?s\.? (soil|person)|\bus soil|united states|clearance|permanent resident|"
                         r"british columbia|alberta|ontario|quebec|qu[ée]bec|manitoba|saskatchewan|nova scotia",
                         re.I)


def _quote(posting: PostingView, field: str) -> str | None:
    return posting.requirements.evidence.get(field)


def _place(value: str) -> str:
    """A place name in a form that compares: no accents, case, dots or apostrophes, single spaces.
    "Montréal" = "Montreal", "St. John's" = "St Johns"."""
    text = "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[.'’]", "", text.lower()).split())


def _city(value: str) -> str:
    """The city of "Calgary, AB", "Calgary AB" or "calgary", in _place form."""
    words = value.split(",")[0].split()
    if len(words) > 1 and words[-1].upper() in PROVINCES:  # "Calgary AB": a province code without the comma
        words = words[:-1]
    return _place(" ".join(words))


CITY_PROVINCE_KEYS = {_place(city): code for city, code in CITY_PROVINCE.items()}  # "st johns" -> "NL"
PROVINCE_NAMES = {**{_place(name): code for code, name in PROVINCES.items()},
                  "newfoundland and labrador": "NL", "pei": "PE"}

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


def _remote_place_for_user(profile: ProfileView, posting: PostingView) -> str | None:
    """A remote posting limited to some places ("Remote - Toronto", "Canada - Remote (ON, AB or BC Only)") that
    names one of the user's cities or the province it is in: that place, else None."""
    text = posting.location_text or ""
    for wanted in profile.locations:
        city = _city(wanted)
        if city and re.search(rf"\b{re.escape(city)}\b", _place(text)):
            return city.title()
        code = CITY_PROVINCE_KEYS.get(city)
        if code and (re.search(rf"\b{code}\b", text) or re.search(rf"\b{PROVINCES[code]}\b", _place(text))):
            return PROVINCES[code].title()
    return None


def user_education_rank(profile: ProfileView) -> int | None:
    """Return the highest completed education rank (a degree still in progress does not count)."""
    return education_profile(profile)[0]


def user_years(profile: ProfileView) -> float | None:
    years = [f.years for f in profile.facts_of("experience") if f.years is not None]
    return max(years) if years else None


def _deadline_date(deadline: datetime) -> date:
    """The calendar day a deadline falls on, in the deadline's own timezone (naive = UTC). A deadline is a day,
    not an instant: one stored as midnight still accepts applications until the end of that day."""
    return as_utc(deadline).date()


def gate_status(posting: PostingView, now: datetime) -> Gate:
    deadline = posting.deadline
    if posting.status == "gone":
        return Gate(name="status", status="FAIL", reason="This posting is closed.")
    if deadline is not None and _deadline_date(deadline) < as_utc(now).astimezone(as_utc(deadline).tzinfo).date():
        return Gate(name="status", status="FAIL", reason="The application deadline has passed.")
    return Gate(name="status", status="PASS", reason="The posting is open.")


def posted_days(posting: PostingView, now: datetime) -> int | None:
    return None if posting.published_at is None else (now - as_utc(posting.published_at)).days


def _ago(days: int) -> str:
    """"today", "1 day ago", "5 days ago" (a date in the future reads as today)."""
    return "today" if days <= 0 else "1 day ago" if days == 1 else f"{days} days ago"


def gate_posted_window(profile: ProfileView, posting: PostingView, now: datetime) -> Gate:
    """Age of the posting. Old but still open is a PASS (the weighted fit takes a small freshness penalty,
    see ml/scorers.py FRESHNESS_PENALTY); only a posting that is no longer active fails here. Closed or
    deadline-passed postings also fail the `status` gate."""
    days = posted_days(posting, now)
    if days is None:
        return Gate(name="posted_window", status="UNKNOWN", reason="We don't know when this was posted.")
    if days <= profile.posted_within_days:
        return Gate(name="posted_window", status="PASS", reason=f"Posted {_ago(days)}.")
    if posting.status == "active":
        return Gate(name="posted_window", status="PASS", reason=f"Posted {days} days ago; still open.")
    return Gate(name="posted_window", status="FAIL",
                reason=f"Posted {days} days ago, older than your {profile.posted_within_days}-day window.")


# ------------------------------------------------------------------ seniority and years
# Seniority read from the posting title. Entry is checked first, so "Senior Intern" stays entry-level.
ENTRY_TITLE = re.compile(r"\b(intern|interns|internship|co-?op|new grads?|new graduate|junior|jr\.?|graduate|"
                         r"student|trainee|entry[- ]level)\b", re.I)
# "Staff <up to four words> Engineer/Developer/Scientist" ("Staff Fullstack Engineer"), not "Staff Accountant".
SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|principal|director|head of)\b|"
                          r"\bstaff (?:[\w+#./-]+ ){0,4}(?:engineer|developer|scientist)\b", re.I)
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
        # An entry-level title never blocks on years, but when the posting states years the reason says so
        # instead of "no years needed" (QA review 2026-12-07: "Junior Data Analyst ... 2+ years of experience"),
        # compared with the user's years, or saying why fewer years still pass (final walk 2026-12-08).
        stated = posting.requirements.years_experience_min
        have = user_years(profile) if stated else None
        if not stated:
            reason = "Entry-level role; no years of experience needed."
        elif have is not None and have >= stated:
            reason = f"Entry-level title; asks for {stated:g}+ years, you have {have:g}."
        else:
            reason = f"Entry-level title; asks for {stated:g}+ years; an entry-level title never blocks."
        return Gate(name="experience", status="PASS", reason=reason, posting_quote=quote)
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


# Soft preference misses: the gate passes, but the job ranks lower (is_soft_miss). Kept next to the reasons
# that use them.
PREFERRED_CITY_MISS = "outside your preferred cities."
PREFERRED_MODE_MISS = "; you prefer "
# open_to_relocate with no relocate_to list: any Canadian city passes, shown lower (a soft miss).
RELOCATE_MISS = "Outside your cities; you're open to moving."
RELOCATE_MATCH = "where you'd move."
CANADA_WORDS = {"canada", "anywhere in canada"}


def _province_code(value: str | None) -> str | None:
    """"ON" or "Ontario" -> "ON"; anything else -> None."""
    if not value:
        return None
    text = value.strip()
    if text.upper() in PROVINCES:
        return text.upper()
    return PROVINCE_NAMES.get(_place(text))  # "Québec", "Newfoundland and Labrador", "P.E.I."


def _relocation_place(profile: ProfileView, posting: PostingView) -> str | None:
    """The place to name when the job is somewhere the user said they would move to (`relocate_to`), else None.

    An entry is "Canada", a province ("AB", "Alberta") or a city ("Calgary, AB"). A province entry matches every
    city in it; the posting's province comes from the posting, else from its city."""
    if not profile.relocate_to:
        return None
    city = _city(posting.city) if posting.city else ""
    province = _province_code(posting.province) or CITY_PROVINCE_KEYS.get(city)
    here = posting.city.strip() if posting.city else (PROVINCES[province].title() if province else "Canada")
    for entry in profile.relocate_to:
        if entry.strip().lower() in CANADA_WORDS:
            return here
        code = _province_code(entry)
        if code and code == province:
            return here
        if not code and city and _city(entry) == city:
            return here
    return None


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
        place = _remote_place_for_user(profile, posting)
        if place:
            return Gate(
                name="location",
                status="PASS",
                reason=f"Remote, open to {place}.",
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

    wanted = {_city(city) for city in profile.locations}

    if posting.city and _city(posting.city) in wanted:
        return Gate(
            name="location",
            status="PASS",
            reason=f"In {posting.city}, one of your cities.",
            posting_quote=quote,
        )

    # Relocation (preferences.open_to_relocate / relocate_to): a place the user would move to passes like one of
    # their cities; "anywhere in Canada" passes every Canadian city, lower in the list. Both win over "hard".
    moved_to = _relocation_place(profile, posting)
    if moved_to:
        return Gate(
            name="location",
            status="PASS",
            reason=f"In {moved_to}, {RELOCATE_MATCH}",
            posting_quote=quote,
        )

    if profile.open_to_relocate and not profile.relocate_to:
        return Gate(
            name="location",
            status="PASS",
            reason=RELOCATE_MISS,
            posting_quote=quote,
        )

    if not posting.city:
        return Gate(
            name="location",
            status="UNKNOWN",
            reason="The posting doesn't specify a city.",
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
        reason=f"In {posting.city}, {PREFERRED_CITY_MISS}",
        posting_quote=quote,
    )


def gate_work_mode(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate hard and soft work-mode preferences."""
    mode = posting.work_mode
    quote = _quote(posting, "work_mode")

    if mode == "unknown" and profile.work_modes:
        return Gate(
            name="work_mode",
            status="UNKNOWN",
            reason="The posting doesn't specify the work mode.",
            posting_quote=quote,
        )

    if not profile.work_modes:  # any mode is fine, so a posting that doesn't say is no open question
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
        reason=f"{mode.capitalize()}{PREFERRED_MODE_MISS}{', '.join(profile.work_modes)}.",
        posting_quote=quote,
    )


# Education rules (lead's decision, 2026-12-06; the full matrix with its sources is docs/EDUCATION_RULES.md).
# A required degree above the user's level is a FAIL: most employers and their screening software enforce a
# stated degree. The gate asks (UNKNOWN) instead of blocking when the user is studying for that degree now,
# holds a graduate certificate / postgraduate diploma one step below it, or the line offers an alternative
# (N years, equivalent experience, publications) we can't fully check. "Preferred" is never a requirement.
# The rules read the line the extractor quoted as evidence, so they work the same for the fake rules and for
# a real model.

# Degree words on a posting line or a CV line, as ranks (1 diploma .. 4 PhD).
DEGREE_WORDS = [(4, r"\b(ph\.?\s?d|doctorate|doctoral)\b"),
                (3, r"\b(master'?s?|m\.?sc|ms|mba|m\.?eng|m\.?a\.?sc)\b|\bm\.s\."),  # "M.S." too
                (2, r"\b(bachelor'?s?|b\.?sc|b\.?eng|bs|b\.?a\.|b\.?comm?|undergraduate degree)\b|\bb\.s\."),
                (1, r"\bdiploma\b")]
# An Ontario College Graduate Certificate (OQF level 9, entered after a diploma or a degree) or a postgraduate
# diploma: more than the credential it builds on, not a master's on paper.
GRAD_CERT = re.compile(r"\b(graduate certificate|post-?graduate (certificate|diploma|program)|graduate diploma)\b",
                       re.I)
# "Currently pursuing / enrolled in a master's or PhD", "MS/PhD in progress": being a student, not a degree held.
STUDENT_STATUS = re.compile(r"\b(pursuing|enrolled|enrol?ment|in progress|working towards?|current(ly)? (a )?"
                            r"(student|undergraduate|graduate|master'?s|ph\.?d)|returning to (school|studies))\b",
                            re.I)
# Only students of one named program may apply ("only open to students in the X program").
PROGRAM_ONLY = re.compile(r"\b(only open to|open only to|restricted to|exclusively for)\b.{0,40}\b(students?|"
                          r"program|programme)\b", re.I)
# "Master's preferred", "a PhD is a plus": wanted, not required. A line that also says required/must is a must.
PREFERRED_ONLY = re.compile(r"\b(preferred|nice to have|an asset|is a plus|a plus|bonus|ideally|desirable)\b", re.I)
SAYS_REQUIRED = re.compile(r"\b(required|requires?|must|mandatory)\b", re.I)
# "Master's, or Bachelor's + 3 years": the lower degree counts only together with N years.
DEGREE_PLUS_YEARS = re.compile(r"(\+|\band\b|\bwith\b|\bplus\b)\s*(at least\s*)?(\d+(?:\.\d+)?)\s*\+?\s*years", re.I)
# "4+ years (or 3+ with a Master's)": the degree only shortens the years; it is not asked for.
DEGREE_SHORTCUT = re.compile(r"\bor\s+\d+(?:\.\d+)?\s*\+?\s*(?:years?\s+)?with (an? )?(master|m\.?sc|ph\.?\s?d|"
                             r"doctorate|bachelor)\S*", re.I)
# "or 4 years of equivalent experience", "PhD, or 3+ years of industry experience": years instead of the degree.
ALT_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*years?\b[^.;]{0,40}\bequivalent|equivalent[^.;]{0,30}?"
                       r"(\d+(?:\.\d+)?)\s*\+?\s*years|\bor\s+(?:at least\s+)?(\d+(?:\.\d+)?)\s*\+?\s*years", re.I)
# "..., or you are currently working toward one": being a student is one accepted option, not the only one.
OR_BEFORE = re.compile(r"\bor\b[^.;]{0,30}$", re.I)
PUBLICATIONS = re.compile(r"\b(publications?|published|peer-reviewed|first-author)\b", re.I)
RECENT_GRAD = re.compile(r"\b(recent(ly)? grad(uate|uated)?s?|new grad(uate)?s?|graduated (with)?in the "
                         r"(last|past))\b", re.I)
# Regulated roles where the degree is a legal condition of the title (keep this list short and tested):
# nursing (BScN for an RN), law (JD/LLB for a lawyer), professional engineering (P.Eng.) and architecture
# (an accredited master's to register, even as an intern architect).
REGULATED_TITLE = re.compile(r"\b(registered nurse|nurse practitioner|rn|lawyer|barrister|solicitor|attorney|"
                             r"p\.? ?eng|professional engineer|(intern|licensed|registered) architect)\b|"
                             r"^architect$", re.I)  # not "Solutions/Software Architect": those are IT titles
# aim_high (a user preference): a master's asked of a bachelor's holder is shown lower instead of blocked, unless
# the posting asks for research experience or publications, which only the user can answer (UNKNOWN).
RESEARCH = re.compile(r"\b(research (experience|track record|background)|publications?|published|peer-reviewed|"
                      r"first-author|thesis|research papers?)\b", re.I)
# Reasons are cut at 90 characters on the cards (ml/score.py _short), so these stay shorter than that.
STRETCH_REASON = "Asks for a master's; you have a bachelor's. Shown lower, as you chose."
# aim_high, row M8: a graduate-certificate student on "currently pursuing a Bachelor's or Master's" is a stretch too.
STUDENT_STRETCH_REASON = "For degree students; you're a current student in a certificate. Shown lower, as you chose."
# A profile education line like "MSc, expected 2027" or "BSc (in progress)" means the user is studying for it.
STUDENT_FACT = re.compile(r"\b(expected|in progress|ongoing|currently|candidate|present)\b", re.I)
HELD_WORDS = {0: "no degree", 1: "a diploma", 2: "a bachelor's", 3: "a master's", 4: "a PhD"}
SHORT = {1: "a diploma", 2: "a bachelor's", 3: "a master's", 4: "a PhD"}
LEVEL_KEYS = {1: "diploma", 2: "bachelor", 3: "master", 4: "phd"}


def degree_levels(text: str) -> set[int]:
    """Every degree rank a line names, for lines like "Bachelor's or Master's"."""
    return {rank for rank, pat in DEGREE_WORDS if re.search(pat, text, re.I)}


def _rank_of(value: str) -> int | None:
    rank = education_rank(value)
    if rank is None:  # a free-text value such as "MSc Computer Science, expected 2027"
        levels = degree_levels(value)
        rank = max(levels) if levels else None
    return rank


def _study_end(end: date) -> date:
    """A year-only date is stored as 1 January (backend/app/services/fact_dates.py); for a graduation it means
    "some time that year", so it counts until 31 December."""
    return date(end.year, 12, 31) if (end.month, end.day) == (1, 1) else end


def education_profile(profile: ProfileView, today: date | None = None) -> tuple[int | None, int | None, bool, bool]:
    """(highest completed rank, highest rank being studied, holds a graduate certificate, studying for one).
    A graduate certificate is never ranked as a diploma, even when the extractor labels it "diploma".
    A fact is "being studied" when its line says so (expected, in progress...) or its end date is after today."""
    today = today or date.today()
    done = studying = None
    cert = cert_studying = False
    facts = profile.facts_of("education")
    for f in facts:
        text = f"{f.value} {f.evidence_quote or ''}"
        current = bool(STUDENT_FACT.search(text)) or (f.end_date is not None and _study_end(f.end_date) > today)
        if GRAD_CERT.search(text):
            cert_studying, cert = cert_studying or current, cert or not current
            continue
        rank = _rank_of(f.value)
        if rank is None:
            continue
        if current:
            studying = rank if studying is None else max(studying, rank)
        else:
            done = rank if done is None else max(done, rank)
    if done is None and studying is None and not (cert or cert_studying):
        done = education_rank(profile.education_level)
    return done, studying, cert, cert_studying


def _is_student(profile: ProfileView, today: date | None = None) -> bool:
    _, studying, _, cert_studying = education_profile(profile, today)
    return studying is not None or cert_studying


def _years_rule(have: float | None, need: float, ok: str, ask: str) -> tuple[GateStatus, str]:
    """Same tolerance as gate_experience: short by 2+ years is a FAIL, closer than that is worth asking."""
    if have is None:
        return "UNKNOWN", f"{ask} We couldn't find your years of experience."
    if have >= need:
        return "PASS", ok
    if need - have >= 2:
        return "FAIL", f"{ask} Your CV shows {have:g} years."
    return "UNKNOWN", f"{ask} Your CV shows {have:g} years: close enough to ask."


def gate_education(profile: ProfileView, posting: PostingView, today: date | None = None) -> Gate:
    """Education against the required degree; one row of docs/EDUCATION_RULES.md per branch below.
    `today` decides which dated education facts are still in progress (default: the real today)."""
    req = posting.requirements
    quote = _quote(posting, "education_min")

    def result(status: GateStatus, reason: str) -> Gate:
        return Gate(name="education", status=status, reason=reason, posting_quote=quote)

    if req.education_min in (None, "none"):
        return result("PASS", "No degree requirement is specified.")

    line = quote or ""
    if DEGREE_SHORTCUT.search(line) and not degree_levels(DEGREE_SHORTCUT.sub(" ", line)):
        return result("PASS", "No degree requirement: a degree only lowers the years asked for.")
    # A line naming several degrees ("MSc or PhD") asks for the lowest, even if the extractor took another.
    named = degree_levels(DEGREE_SHORTCUT.sub(" ", line)) or {education_rank(req.education_min) or 0}
    need = min(named)
    degree = EDU_WORDS.get(LEVEL_KEYS.get(need, ""), EDU_WORDS[req.education_min])
    done, studying, cert, cert_studying = education_profile(profile, today)
    has_cert = cert or cert_studying
    if done is None:
        held = ("a graduate certificate" if cert else f"{HELD_WORDS[studying]} in progress" if studying is not None
                else "no degree we could read")
    else:
        held = HELD_WORDS[done] + (" and a graduate certificate" if cert else "")

    # Student-only postings: program-only, then "currently pursuing / enrolled in".
    if PROGRAM_ONLY.search(line):
        if _is_student(profile, today):
            return result("UNKNOWN", "Only open to students of a named program: check that yours qualifies.")
        return result("FAIL", "Only open to students of a named program.")
    student = STUDENT_STATUS.search(line)
    if student and OR_BEFORE.search(line[:student.start()]):  # students are one option among others
        if studying is not None and (done is None or done < need):
            return result("PASS", "Accepts current students; you are one.")
    elif student:
        if studying is not None and studying in named:
            return result("PASS", "Asks for current students at your level; you are one.")
        if studying is not None and studying < min(named):
            return result("FAIL", f"Asks for students working toward {SHORT[min(named)]} or higher; "
                                  f"you're studying for {HELD_WORDS[studying]}.")
        if cert_studying and min(named) >= 4:
            return result("FAIL", "Asks for PhD students; you're in a graduate certificate program.")
        # H4: with aim_high, a postgraduate program counts as a bachelor's-level student; strict asks (below).
        if cert_studying and min(named) <= 2 and profile.degree_strictness == "aim_high":
            return result("PASS", STUDENT_STRETCH_REASON)
        if cert_studying:
            return result("UNKNOWN", "Asks for degree students; you're in a graduate certificate program. "
                                     "Ask if it counts.")
        return result("UNKNOWN", "Asks for current students; ask the recruiter if graduates are considered.")

    if PREFERRED_ONLY.search(line) and not SAYS_REQUIRED.search(line):
        return result("PASS", f"Prefers {degree}; not required.")

    top = max(named)
    if done is not None and done >= need:
        if done < top and PUBLICATIONS.search(line):
            return result("UNKNOWN", f"Asks for {SHORT[top]}, or {SHORT[need]} with publications: we can't "
                                     "check publications. Confirm yours.")
        years = DEGREE_PLUS_YEARS.search(line)
        if done < top and years:
            status, reason = _years_rule(user_years(profile), float(years.group(3)),
                                         f"Asks for {SHORT[top]}, or {SHORT[need]} with {years.group(3)}+ years; "
                                         "you have both.",
                                         f"Asks for {SHORT[top]}, or {SHORT[need]} with {years.group(3)}+ years.")
            return result(status, reason)
        if RECENT_GRAD.search(line):
            return result("UNKNOWN", f"Asks for a recent graduate with {degree}: check that your graduation "
                                     "date fits.")
        return result("PASS", f"Asks for {degree}; you have it.")

    if REGULATED_TITLE.search(posting.title):
        return result("FAIL", f"Requires {degree}: a legal condition for this title.")

    alternative = ALT_YEARS.search(line)
    if alternative:
        n = float(next(g for g in alternative.groups() if g))
        status, reason = _years_rule(user_years(profile), n, f"Accepts {n:g}+ years of experience instead; "
                                     "you have them.", f"Asks for {degree} or {n:g}+ years of experience.")
        return result(status, reason)
    if req.education_equivalent_experience:
        return result("UNKNOWN", "Accepts equivalent experience; equivalence needs confirmation.")

    if studying is not None and studying >= need:
        return result("UNKNOWN", f"Requires {degree}; you're working toward one. Ask if they'd consider you "
                                 "before you finish.")
    # aim_high (rows M1-M6): only a master's over a completed bachelor's; a PhD, a diploma or a regulated title
    # (handled above) are unchanged, and the alternatives above (years, equivalent experience) still come first.
    if profile.degree_strictness == "aim_high" and need == 3 and done == 2:
        if RESEARCH.search(f"{line}\n{posting.description or ''}"):
            return result("UNKNOWN", "Asks for a master's and research experience or publications: needs your "
                                     "answer.")
        return result("PASS", STRETCH_REASON)
    if has_cert and need <= 3 and (done is None or done == need - 1):
        cert_words = "a graduate certificate" if cert else "a graduate certificate in progress"
        return result("UNKNOWN", f"Requires {degree}; you have {cert_words}, which some "
                                 "employers count as close. Ask.")
    if done is None and studying is None and not has_cert:
        return result("UNKNOWN", f"Asks for {degree}; we don't know your education yet.")

    return result("FAIL", f"Requires {degree}; you have {held}.")


def is_soft_miss(gate: Gate) -> bool:
    """A passing gate that still counts against the job: a city outside the preferred ones (also when the user is
    open to moving anywhere in Canada), a work mode the user doesn't prefer (both soft, so not blocked), or a degree
    stretch the user chose to see. The reason's kind is then
    "lower" (ml/score.py build_reasons), shown with an amber down mark instead of the green check."""
    if gate.status != "PASS":
        return False
    if gate.name == "location":
        return gate.reason.endswith(PREFERRED_CITY_MISS) or gate.reason == RELOCATE_MISS
    if gate.name == "work_mode":
        return PREFERRED_MODE_MISS in gate.reason
    return is_degree_stretch([gate])


def is_degree_stretch(gates: list[Gate]) -> bool:
    """The education gate passed only because the user chose aim_high: a master's job with a bachelor's held (M1), or
    a degree-student line for a graduate-certificate student (M8)."""
    return any(g.name == "education" and g.status == "PASS" and g.reason in (STRETCH_REASON, STUDENT_STRETCH_REASON)
               for g in gates)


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
        reason=f"Needs your answer: do you hold {licence_label(missing[0])}?",
        posting_quote=quote,
    )


def gate_language(profile: ProfileView, posting: PostingView) -> Gate:
    """Evaluate required languages without assuming proficiency."""
    # normalize_language: "Français" on a CV meets "French" on a posting (and accents don't matter).
    required = [
        normalize_language(lang)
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
        language = normalize_language(fact.value)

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

    if GENERIC_RIGHT_TO_WORK.search(text) and not NOT_GENERIC.search(text):
        if held & NEGATIVE_WORK_AUTHORIZATION_FACTS:
            return result("FAIL", "Requires the right to work in Canada.")
        if held & (CANADIAN_CITIZENSHIP_FACTS | CANADIAN_WORK_AUTHORIZATION_FACTS):
            return result("PASS", "Asks for the right to work in Canada; you have it.")

    return result(
        "UNKNOWN",
        "The specific work authorization requirement needs confirmation.",
    )


# ------------------------------------------------------------------ co-op / internship term and program
# A specific work term ("Summer 2027"), a work-term length ("8-month", "12-16 month"), "must be returning to
# studies" and "enrolled in the X program" are checked against the optional profile fields (ProfileView
# available_terms, available_months, returning_to_studies, program). Unknown or different gives UNKNOWN: an open
# question shown to the user, never a FAIL and never silently ignored. A term only counts on a co-op/intern posting.
TERM_COOP = re.compile(r"\b(co-?op|intern(ship)?s?|work term|placement)\b", re.I)
TERM_NAME = re.compile(r"\b(winter|spring|summer|fall|autumn)\s+(20\d\d)\b", re.I)
_TERM_WORD = r"(?:co-?op|intern\w*|work term|term|placement|contract)"
_MONTHS = r"(\d{1,2})(?:\s*(?:-|to|–)\s*(\d{1,2}))?"
# "8-month co-op", "12-16 month internship" / "work term of 8 months", "internship lasts 4 months": only a number of
# months tied to the term counts, not "6 months of experience" or "within 12 months".
TERM_MONTHS = re.compile(rf"\b{_MONTHS}[\s-]*months?\b(?=[^.]{{0,12}}\b{_TERM_WORD}\b)|"
                         rf"\b{_TERM_WORD}\b[^.]{{0,20}}?\b{_MONTHS}[\s-]*months?\b", re.I)
TERM_RETURNING = re.compile(r"\b(must be|should be|are|be) returning (?:to )?(?:school|studies|full[- ]time studies)\b|"
                            r"\breturning (?:student|to (?:school|studies))\b", re.I)
TERM_PROGRAM = re.compile(r"\b(?:enrolled|enroll?ed|registered) in (?:an? |the )?(?P<name>[A-Z][\w &/,.'-]{2,60}?) "
                          r"(?:program|programme|degree)\b")
PROGRAM_STOP = {"program", "programme", "degree", "bachelor", "master", "masters", "of", "in", "and", "the", "a", "an",
                "science", "arts", "bsc", "msc", "an accredited", "university", "college"}


def _term_key(term: str) -> str:
    season, year = term.lower().split()
    return f"{'fall' if season == 'autumn' else season} {year}"


def _program_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if w not in PROGRAM_STOP and len(w) > 2}


def gate_term(profile: ProfileView, posting: PostingView) -> Gate | None:
    """Co-op / internship term, work-term length, returning-student and program requirements vs the profile.
    None when the posting asks for none of them: the gate only appears where it applies, so every other posting
    keeps its nine gates."""
    text = f"{posting.title}\n{posting.description}"
    coop = bool(TERM_COOP.search(text))
    open_reasons: list[str] = []
    quote: str | None = None

    terms = {_term_key(m.group(0)): m.group(0).title() for m in TERM_NAME.finditer(text)} if coop else {}
    if terms:
        quote = next(iter(terms.values()))
        wanted = " or ".join(terms.values())
        mine = {_term_key(t) for t in profile.available_terms if TERM_NAME.search(t)}
        if not profile.available_terms:
            open_reasons.append(f"Asks for {wanted}; add the terms you can work to check.")
        elif not mine & set(terms):
            open_reasons.append(f"Asks for {wanted}; you listed {', '.join(profile.available_terms)}.")

    months = TERM_MONTHS.search(text) if coop else None
    if months:
        nums = [int(g) for g in months.groups() if g]
        low, high = nums[0], nums[-1]
        quote = quote or months.group(0)
        asked = f"{low}-{high}" if high != low else f"{low}"
        if profile.available_months is None:
            open_reasons.append(f"A {asked}-month work term; add how long you can work to check.")
        elif not low <= profile.available_months <= high:
            open_reasons.append(f"A {asked}-month work term; you listed {profile.available_months} months.")

    returning = TERM_RETURNING.search(text)
    if returning:
        quote = quote or returning.group(0)
        if profile.returning_to_studies is None:
            open_reasons.append("Asks you to be returning to studies; say whether you will.")
        elif not profile.returning_to_studies:
            open_reasons.append("Asks you to be returning to studies; your profile says you won't.")

    program = TERM_PROGRAM.search(text)
    if program:
        quote = quote or program.group(0)
        name = program.group("name").strip()
        if not profile.program:
            open_reasons.append(f"Asks for enrolment in {name}; add your program to check.")
        elif not _program_words(name) & _program_words(profile.program):
            open_reasons.append(f"Asks for enrolment in {name}; your program is {profile.program}.")

    if open_reasons:
        return Gate(name="term", status="UNKNOWN", reason=open_reasons[0], posting_quote=quote)
    if quote:
        return Gate(name="term", status="PASS", reason="The term, length and program asked for fit your profile.",
                    posting_quote=quote)
    return None


def evaluate_gates(profile: ProfileView, posting: PostingView, now: datetime | None = None) -> list[Gate]:
    now = now or datetime.now(UTC)
    gates = [gate_location(profile, posting), gate_work_mode(profile, posting),
             gate_education(profile, posting, now.date()),
             gate_licence(profile, posting), gate_language(profile, posting), gate_authorization(profile, posting),
             gate_posted_window(profile, posting, now), gate_status(posting, now), gate_experience(profile, posting)]
    term = gate_term(profile, posting)
    return gates + [term] if term else gates


def eligibility(gates: list[Gate]) -> GateStatus:
    statuses = {g.status for g in gates}
    return "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"
