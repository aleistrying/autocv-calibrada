"""Rule-based answers for FakeProvider. Deterministic, offline, and a usable baseline in its own right.

Each function reads the same tagged user message a real model would get (see prompts/*.md) and
returns a JSON string in the same schema. Agent routing is keyword based so agent tests are stable.

Extraction and agent rules depend on the prompt version: a rule added for version N stands for an
instruction that prompt version N adds (see prompts/CHANGELOG.md). Older versions keep their original
rules, so their eval baselines can be reproduced. No rule looks at a specific dataset item.
"""

from __future__ import annotations

import json
import re
from datetime import date

from ai.contracts import LLMRequest
from ml.taxonomy import find_skills


def _tag(text: str, name: str) -> str:
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", text, re.S)
    return m.group(1).strip() if m else ""


def respond(req: LLMRequest) -> str:
    """Dispatch by prompt name to a rule handler; returns its dict as JSON (unknown prompt: a harmless answer)."""
    handlers = {"cv_extract": cv_extract, "job_extract": job_extract, "agent_system": agent_step,
                "rag_answer": rag_answer, "judge_match": judge_match, "judge_answer": judge_answer,
                "judge_faithfulness": judge_faithfulness, "rerank_judge": rerank_judge,
                "role_suggest": role_suggest}
    handler = handlers.get(req.prompt_name)
    if handler is None:
        return json.dumps({"answer": "fake provider has no rule for this prompt"})
    if handler in (agent_step, cv_extract, job_extract):  # these rules depend on the prompt version
        return json.dumps(handler(req.user, req.prompt_version))
    return json.dumps(handler(req.user))


def _version(version: str | int) -> int:
    return int(str(version).lstrip("v") or 1)


# ------------------------------------------------------------------ CV extraction
EDU_PATTERNS = [("phd", r"\b(ph\.?d|doctorate)\b"),
                ("master", r"\bmaster'?s?\b|\bm\.?sc\b|(?-i:\bMS\b)|\bm\.s\.|\bmba\b"),
                ("bachelor", r"\bbachelor'?s?\b|\bb\.sc\b|\bb\.eng\b|\bb\.a\.?\b"),
                ("diploma", r"\b(college )?diploma\b|\badvanced diploma\b")]
# "(or 2+ with a Master's)": the degree only lowers the years asked for (job_extract, all versions).
GRAD_CERT_LINE = re.compile(r"\b(graduate certificate|post-?graduate (certificate|diploma)|graduate diploma)\b", re.I)
DEGREE_SHORTCUT = re.compile(r"\bwith (an? )?(master'?s?|m\.sc|ph\.?d|doctorate|bachelor'?s?)\b", re.I)
LICENCE_PATTERNS = [r"Engineer-in-Training \(EIT\)", r"\bEIT\b", r"\bP\.Eng\.?", r"\bCPA\b", r"\bLLQP\b",
                    r"CNO registration(?: \((?:RN|RPN)\))?", r"\b309A\b[^,.\n]*", r"\b313A\b[^,.\n]*",
                    r"\bG2 gas licence\b", r"LSO (?:paralegal|lawyer) licence", r"\bRN\b"]
DOMAINS = {"healthcare": r"\bhealth(care)?\b|hospital|clinical|patient",
           "public sector": r"public sector|government|federal",
           "manufacturing": r"manufactur|industrial equipment|\bmachinery\b|\bmachining\b|\bmachine shop\b",
           "finance": r"\bbank(s|ing)?\b|\bfinanc|payment",
           "insurance": r"insurance|\bclaims (adjust|processing|handling)|underwrit",
           "legal": r"\blaw\b|legal|litigation",
           "construction": r"construction|building projects|site plans",
           "retail": r"retail|\bstore (manager|associate|clerk|operations)|\bin-store\b",
           "software": r"software|developer|web application", "cybersecurity": r"security operations|\bcyber",
           "building systems": r"hvac|building systems|ductwork|bim coordination"}
LANG_LEVEL = {"fluent": 3, "native": 3, "advanced": 3, "professional": 3, "bilingual": 3, "proficient": 3,
              "intermediate": 2, "conversational": 2, "basic": 1, "beginner": 1}
CEFR_LEVEL = {"c1": 3, "c2": 3, "b1": 2, "b2": 2, "a1": 1, "a2": 1}


def language_level(note: str) -> int:
    """Level 1-3 from the text next to a language: a proficiency word first, else a CEFR code (whole word,
    any case); 2 (working) when neither is there."""
    words = re.findall(r"[a-z0-9]+", note.lower())
    for w in words:
        if w in LANG_LEVEL:
            return LANG_LEVEL[w]
    for w in words:
        if w in CEFR_LEVEL:
            return CEFR_LEVEL[w]
    return 2


# Proficiency words a CV uses for a skill. From v2 they are read only from the skill's own list item.
SKILL_LEVEL = {"basic": 1, "introductory": 1, "beginner": 1, "intermediate": 2, "working": 2, "advanced": 3,
               "expert": 3}
# cv_extract.v2: a licence the line says is not held yet (or not any more) is not a fact.
NOT_HELD = re.compile(r"working toward|in progress|pursuing|candidate|expired|planned|studying for", re.I)
# "with 4 years of experience" is overall experience, not years with each skill named on that line.
OVERALL_YEARS = re.compile(r"with (\d+(?:\.\d+)?)\s*\+?\s*years", re.I)


# cv_extract.v3: overall years written as a word ("with five years of experience").
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}
_NUM = r"(\d+(?:\.\d+)?|" + "|".join(NUMBER_WORDS) + r")"
OVERALL_YEARS_V3 = re.compile(rf"\bwith (?:over |more than |nearly |about )?{_NUM}\s*\+?\s*years|"
                              rf"^(?:over |more than |nearly |about )?{_NUM}\s*\+?\s*years of (?:\w+ )?experience",
                              re.I)
# cv_extract.v4: years from the date ranges of an "Experience" section ("Jun 2021 to Present", "2019-2022").
EXPERIENCE_HEAD = re.compile(r"^(work |professional |relevant )?(experience|employment history|work history)\s*:?$",
                             re.I)
SECTION_HEAD = re.compile(r"^(education|skills|technical skills|projects|certifications?|licen[cs]es|languages|"
                          r"volunteer\w*|awards|publications|interests|summary|profile|references)\s*:?$", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"], start=1)}
_WHEN = r"(?:([a-z]{3})[a-z]*\.?\s+)?((?:19|20)\d\d)"
DATE_RANGE = re.compile(rf"{_WHEN}\s*(?:-|–|—|to)\s*(?:{_WHEN}|(present|current|now|today))", re.I)


def _month_index(month: str | None, year: str, default_month: int) -> int:
    """Months since year 0, so ranges can be merged; an unknown month uses `default_month`."""
    m = MONTHS.get((month or "").lower()[:3], default_month)
    return int(year) * 12 + m - 1


def years_from_ranges(lines: list[str], today: date) -> tuple[float | None, str | None]:
    """Total years covered by the date ranges in the Experience section: the UNION of the ranges (overlapping
    jobs count once), each capped at `today`. A year with no month starts in January; an end year with no
    month ends in January of that year, so "2019-2022" is 3 years. Returns (years, first range line)."""
    spans, quote, inside = [], None, False
    now = today.year * 12 + today.month - 1
    for line in lines:
        if EXPERIENCE_HEAD.match(line):
            inside = True
            continue
        if inside and SECTION_HEAD.match(line):
            inside = False
        if not inside:
            continue
        for m in DATE_RANGE.finditer(line):
            start = _month_index(m.group(1), m.group(2), 1)
            end = now if m.group(5) else _month_index(m.group(3), m.group(4), 1)
            end = min(end, now)
            if end > start:
                spans.append((start, end))
                quote = quote or line
    if not spans:
        return None, None
    total, cur_start, cur_end = 0, None, None
    for start, end in sorted(spans):
        if cur_end is None or start > cur_end:
            total += (cur_end - cur_start) if cur_end is not None else 0
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    total += cur_end - cur_start
    return round(total / 12, 1), quote


def _overall_years_v3(lines: list[str], today: date, ranges: bool = False) -> tuple[float, str] | None:
    """Stated overall years (digits or a word) win; otherwise, with `ranges` (cv_extract.v4), the
    Experience section's date ranges."""
    for line in lines:
        m = OVERALL_YEARS_V3.search(line)
        if m:
            word = (m.group(1) or m.group(2)).lower()
            return float(NUMBER_WORDS.get(word) or word), line
    if not ranges:
        return None
    years, quote = years_from_ranges(lines, today)
    return (years, quote) if years else None


def _skill_item(line: str, skill: str) -> str:
    """The comma/semicolon-separated part of `line` that names `skill`, e.g. "Tableau (basic)"."""
    return next((item for item in re.split(r"[,;]", line) if skill in find_skills(item)), line)


def _stated_level(text: str) -> int | None:
    word = next((w for w in SKILL_LEVEL if re.search(rf"\b{w}\b", text, re.I)), None)
    return SKILL_LEVEL[word] if word else None


def cv_extract(user: str, version: str | int = 1, today: date | None = None) -> dict:
    """Rule-based CV facts from the <cv> block; `version` follows the prompt version, `today` pins dates."""
    v = _version(version)
    today = today or date.today()
    text = _tag(user, "cv") or user
    lines = [ln.strip(" -•\t") for ln in text.splitlines() if ln.strip()]
    facts: list[dict] = []
    seen_skills: set[str] = set()
    # v3 (few-shot example): a level stated for a skill anywhere, such as a skills list, applies to it.
    levels_anywhere: dict[str, int] = {}
    if v >= 3:
        for item in (it for line in lines for it in re.split(r"[,;]", line)):
            level = _stated_level(item)
            for skill in find_skills(item) if level else []:
                levels_anywhere.setdefault(skill, level)
    for line in lines:
        years_m = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*years", line, re.I)
        if v >= 2 and OVERALL_YEARS.search(line):
            years_m = None  # v2: overall years go on the experience fact only
        for skill in find_skills(line):
            if skill in seen_skills:
                continue
            seen_skills.add(skill)
            if v >= 2:  # v2: a level only when the CV states one for this skill, otherwise null
                level = _stated_level(_skill_item(line, skill)) or levels_anywhere.get(skill)
            else:
                after = line.lower().split(skill.split()[0], 1)[-1][:25]
                level = 1 if re.search(r"basic|introductory|beginner", after) else 2
            facts.append({"kind": "skill", "value": skill, "level": level,
                          "years": float(years_m.group(1)) if years_m else None, "evidence_quote": line})
    for line in lines:
        # A graduate certificate / postgraduate diploma has no level of its own in the prompt's list, so it is
        # labelled "diploma" like a model would; its quoted line lets the education gate tell it apart.
        if GRAD_CERT_LINE.search(line):
            facts.append({"kind": "education", "value": "diploma", "evidence_quote": line})
            continue
        for level, pat in EDU_PATTERNS:
            if re.search(pat, line, re.I) and re.search(r"degree|bachelor|master|diploma|ph\.?d|engineering|science",
                                                        line, re.I):
                facts.append({"kind": "education", "value": level, "evidence_quote": line})
                break
    overall = _overall_years_v3(lines, today, ranges=v >= 4) if v >= 3 else None
    if overall:  # v3: stated overall years, also written as words; v4: else from Experience date ranges
        facts.append({"kind": "experience", "value": "Professional experience", "years": overall[0],
                      "evidence_quote": overall[1]})
    for line in lines if v < 3 else []:
        m = OVERALL_YEARS.search(line)
        if m:
            facts.append({"kind": "experience", "value": "Professional experience",
                          "years": float(m.group(1)), "evidence_quote": line})
            break
    for line in lines:
        for lang in ("English", "French", "Spanish", "Mandarin", "Arabic", "Punjabi"):
            m = re.search(rf"{lang}\s*(?:\(([^)]*)\)|\b([ABC][12])\b)", line, re.I)
            if m:
                facts.append({"kind": "language", "value": lang.lower(),
                              "level": language_level(m.group(1) or m.group(2)), "evidence_quote": line})
    for line in lines:
        held = not (v >= 2 and NOT_HELD.search(line))
        for pat in LICENCE_PATTERNS if held else []:
            m = re.search(pat, line)
            if m:
                value = "EIT" if "EIT" in m.group(0) else m.group(0).strip()
                facts.append({"kind": "licence", "value": value, "evidence_quote": line})
                break
        if re.search(r"citizen|permanent resident|work permit", line, re.I):
            facts.append({"kind": "authorization", "value": line.rstrip("."), "evidence_quote": line})
    if v >= 2:  # v2: a domain needs one line that says it, and that line is its quote
        for domain, pat in DOMAINS.items():
            line = next((ln for ln in lines[:6] if re.search(pat, ln.lower())), None)
            if line:
                facts.append({"kind": "domain", "value": domain, "evidence_quote": line})
        return {"facts": facts}
    joined = " ".join(lines[:6]).lower()
    for domain, pat in DOMAINS.items():
        if re.search(pat, joined):
            facts.append({"kind": "domain", "value": domain, "evidence_quote": lines[0] if lines else ""})
    return {"facts": facts}


# ------------------------------------------------------------------ job requirement extraction
MUST_HEAD = re.compile(r"^(must have|requirements|required|qualifications|what you bring|you have)\b", re.I)
NICE_HEAD = re.compile(r"^(nice to have|assets?|preferred|bonus|good to have)\b", re.I)
OTHER_HEAD = re.compile(r"^(what you will do|responsibilities|about|work arrangement|salary|benefits)\b", re.I)
LANGS = ["english", "french", "spanish", "mandarin"]
# job_extract.v2: without a requirements heading, only lines that state a requirement are requirements
# (a responsibility such as "You will build dashboards" is not).
STATES_REQUIREMENT = re.compile(r"\b(required|requires?|must|need|needs|minimum|knowledge of|proficien\w*)\b|"
                                r"\bexperience (with|in)\b|\d+\s*\+?\s*(?:-|to)?\s*\d*\s*years", re.I)
# job_extract.v3 (few-shot example): a line marked as an asset is nice-to-have even inside "Requirements".
ASSET_LINE = re.compile(r"\b(an asset|is a plus|a plus|nice to have|preferred|bonus)\b", re.I)
# job_extract.v3 (few-shot example): "3 to 5 years" or "3-5 years" means a minimum of 3.
YEARS_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*\d+(?:\.\d+)?\s*years", re.I)
# A number of years that is not experience: how old the company is ("founded 150 years ago", "for over 30 years",
# "75 years of history") or a legal age ("must be 18 years of age", "18 years old").
YEARS_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*years?\b", re.I)
NOT_EXPERIENCE_AFTER = re.compile(r"^\s*(?:ago|old\b|of age|of (?:history|operations?|service|innovation|excellence|"
                                  r"success|tradition|growth|leadership|combined)|in business)", re.I)
NOT_EXPERIENCE_BEFORE = re.compile(
    r"(?:\b(?:founded|established|celebrating|for (?:over|more than|nearly|almost|the (?:past|last))|"
    r"(?:in business|around|operating|serving|been)\b[^.]{0,30}\bfor)\s*(?:over |more than |nearly |almost )?$)",
    re.I)
HAS_EXPERIENCE_WORD = re.compile(r"experience|hands-on|working|proven|background", re.I)


def years_required(line: str, ranges: bool = False) -> float | None:
    """The first number of years on a line that asks for experience; company age and legal age are skipped.
    `ranges` (job_extract.v3+) reads "3 to 5 years" as a minimum of 3."""
    pattern = YEARS_RANGE if ranges else None
    for m in ([*pattern.finditer(line)] if pattern else []) + [*YEARS_NUMBER.finditer(line)]:
        tail, head = line[m.end():], line[:m.start()]
        if NOT_EXPERIENCE_AFTER.match(tail):
            continue
        if NOT_EXPERIENCE_BEFORE.search(head) and not HAS_EXPERIENCE_WORD.search(tail[:40]):
            continue
        return float(m.group(1))
    return None


# job_extract.v4: skills offered as alternatives ("one or more of X, Y or Z", "such as X or Y", "X or Y") are ONE
# must-have "x or y or z". A list phrase makes the rest of the line one group; otherwise a clause (split at "and"
# or ";") with an "or" that is not "or equivalent/related/similar" is one group.
ALT_LIST = re.compile(r"\b(?:one or more of|any of|at least one of|one of|either|such as|e\.g\.)\s*:?\s*(?P<alts>.+)$",
                      re.I)
CLAUSE_SPLIT = re.compile(r"\s+and\s+|;", re.I)
OR_WORD = re.compile(r"\bor\b(?!\s+(?:equivalent|related|similar|a related))", re.I)
# job_extract.v4: generic CS fundamentals are left out when the posting asks for a degree or 2+ years.
FUNDAMENTALS = {"data structures": r"data structures?", "algorithms": r"\balgorithms?\b",
                "object-oriented programming": r"object[- ]oriented (?:programming|design)|\boop\b",
                "computer science fundamentals": r"(?:computer science|cs) fundamentals",
                "software development lifecycle": r"software development life ?cycle|\bsdlc\b"}


# Reading the posting text (every version): a heading may share its line with the first requirements
# ("Requirements: SQL, Excel and Tableau."), and one line may hold several sentences ("French required. Valid G
# driver's licence."). Each sentence is read on its own, so a language line no longer hides the licence after it.
# A sentence ends at ". " before a capital or digit, after a lowercase letter, digit, ")" or "%", so "B.A. Economics"
# and "e.g. SQL" stay whole.
SENTENCE_END = re.compile(r"(?<=[a-z0-9)%])(?<!e\.g)(?<!i\.e)\.\s+(?=[A-Z0-9])")
# A licence, registration or certification the posting asks for; "no licence required" is not one.
LICENCE_LINE = re.compile(r"licen[cs]e|registration|certificate of|certification|\bcertified\b|designation", re.I)
NO_LICENCE = re.compile(r"\bno\b[^.]*licen[cs]e|not required|not necessary", re.I)
# job_extract.v2 filter (no requirements heading): degree, licence and certification lines also state a requirement.
STATES_CREDENTIAL = re.compile(r"\b(bachelor|master|ph\.?d|degree|diploma)\b|licen[cs]e|certif\w*", re.I)


def _heading(line: str) -> tuple[str | None, str]:
    """(zone, rest of the line) when the line starts with a section heading, else (None, line).

    "Requirements:" alone gives ("must", ""); "Requirements: SQL and Excel." gives ("must", "SQL and Excel.")."""
    for zone, pattern in (("must", MUST_HEAD), ("nice", NICE_HEAD), ("other", OTHER_HEAD)):
        if pattern.match(line):
            head, colon, rest = line.partition(":")
            return zone, rest.strip() if colon and len(head) <= 40 else ""
    return None, line


def sentences(line: str) -> list[str]:
    """The sentences of one posting line, each copied verbatim (so it stays a valid evidence quote)."""
    return [part.strip() for part in SENTENCE_END.split(line) if part.strip()]


def skill_groups(line: str) -> list[str]:
    """job_extract.v4: the must-have items of one line, alternatives joined by " or " (see ALT_LIST)."""
    m = ALT_LIST.search(line)
    if m:
        before, alts = find_skills(line[:m.start()]), find_skills(m["alts"])
        return before + ([" or ".join(alts)] if len(alts) > 1 else alts)
    out: list[str] = []
    for clause in CLAUSE_SPLIT.split(line):
        found = find_skills(clause)
        out += [" or ".join(found)] if len(found) > 1 and OR_WORD.search(clause) else found
    return out


def job_extract(user: str, version: str | int = 1) -> dict:
    """Rule-based posting requirements from the <posting> block, split by must/nice section headings."""
    v = _version(version)
    text = _tag(user, "posting") or user
    zone = "intro"
    must_lines, nice_lines, all_lines = [], [], []
    for raw in text.splitlines():
        line = raw.strip(" -•\t")
        if not line:
            continue
        head_zone, rest = _heading(line)
        zone = head_zone or zone
        for sentence in sentences(rest):
            all_lines.append(sentence)
            (must_lines if zone == "must" else nice_lines if zone == "nice" else []).append(sentence)
    if not must_lines and not nice_lines:
        must_lines = all_lines if v < 2 else [ln for ln in all_lines if STATES_REQUIREMENT.search(ln)
                                               or STATES_CREDENTIAL.search(ln)
                                               or (v >= 3 and ASSET_LINE.search(ln))]
    if v >= 3:
        nice_lines = [ln for ln in must_lines if ASSET_LINE.search(ln)] + nice_lines
        must_lines = [ln for ln in must_lines if not ASSET_LINE.search(ln)]
    out: dict = {"must_skills": [], "nice_skills": [], "education_min": None,
                 "education_equivalent_experience": None, "years_experience_min": None,
                 "languages_required": [], "languages_preferred": [], "licences_required": [],
                 "work_authorization_text": None, "domain": [], "evidence": {}}
    ev = out["evidence"]
    fundamentals: list[str] = []
    for line in must_lines:
        low = line.lower()
        lang_hits = [lang for lang in LANGS if lang in low]
        if lang_hits and re.search(r"required|must|fluen|bilingual", low) and "not required" not in low:
            out["languages_required"] = sorted(set(out["languages_required"]) | set(lang_hits))
            ev.setdefault("languages_required", line)
            continue
        if re.search(r"security clearance|eligible to work|work permit|citizenship", low):
            out["work_authorization_text"] = line
            ev.setdefault("work_authorization_text", line)
            continue
        if NO_LICENCE.search(line) and LICENCE_LINE.search(line):
            continue
        if line.lower().startswith("must hold") or LICENCE_LINE.search(line):
            out["licences_required"].append(re.sub(r"^must hold\s+", "", line, flags=re.I))
            ev.setdefault("licences_required", line)
            continue
        # Every version's prompt asks for education_MIN, so a line naming several degrees ("Bachelor's or
        # Master's") gives the lowest one, and a degree that only shortens the years ("3+ years, or 2+ with a
        # Master's") is not an education requirement at all.
        degree_text = DEGREE_SHORTCUT.sub(" ", line)
        edu = next((lvl for lvl, pat in reversed(EDU_PATTERNS) if re.search(pat, degree_text, re.I)), None)
        if edu and out["education_min"] is None:
            out["education_min"] = edu
            out["education_equivalent_experience"] = "equivalent experience" in low
            if v >= 2:  # v2: true only when stated; not mentioned is unknown (null), not false
                out["education_equivalent_experience"] = True if "equivalent experience" in low else None
                if out["education_equivalent_experience"]:
                    ev["education_equivalent_experience"] = line
            ev["education_min"] = line
            continue
        years = years_required(line, ranges=v >= 3)
        if years is not None and out["years_experience_min"] is None:
            out["years_experience_min"] = years
            ev["years_experience_min"] = line
        if v >= 4:  # v4: fundamentals are listed only when no degree or 2+ years is asked (decided below)
            fundamentals += [name for name, pat in FUNDAMENTALS.items()
                             if re.search(pat, low) and name not in fundamentals]
        # Every version's prompt asks for the must-have skills, so a years line ("5+ years of Python")
        # gives both the years and its skills.
        for skill in (skill_groups(line) if v >= 4 else find_skills(line)):
            if skill not in out["must_skills"]:
                out["must_skills"].append(skill)
                ev.setdefault("must_skills", line)
    covered = out["education_min"] in ("bachelor", "master", "phd") or (out["years_experience_min"] or 0) >= 2
    if fundamentals and not covered:  # v4: no degree or years requirement, so the fundamentals stay must-haves
        out["must_skills"] += [f for f in fundamentals if f not in out["must_skills"]]
        ev.setdefault("must_skills", next(ln for ln in must_lines if any(
            re.search(FUNDAMENTALS[f], ln.lower()) for f in fundamentals)))
    for line in nice_lines:
        low = line.lower()
        lang_hits = [lang for lang in LANGS if lang in low]
        if lang_hits:
            out["languages_preferred"] = sorted(set(out["languages_preferred"]) | set(lang_hits))
            ev.setdefault("languages_preferred", line)
            continue
        for skill in find_skills(line):
            if skill not in out["must_skills"] and skill not in out["nice_skills"]:
                out["nice_skills"].append(skill)
                ev.setdefault("nice_skills", line)
    if v >= 2:  # v2: a domain needs one line that says it, and that line is its quote
        for domain, pat in DOMAINS.items():
            line = next((ln for ln in all_lines[:4] if re.search(pat, ln.lower())), None)
            if line:
                out["domain"].append(domain)
                ev.setdefault("domain", line)
        return out
    joined = " ".join(all_lines[:4]).lower()
    out["domain"] = [d for d, pat in DOMAINS.items() if re.search(pat, joined)]
    return out


# ------------------------------------------------------------------ agent
STATUS_WORDS = ["applied", "interview", "offer", "rejected", "withdrawn", "saved"]
CITY_WORDS = ["ottawa", "toronto", "mississauga", "montreal", "vancouver", "calgary", "hamilton", "windsor",
              "kingston", "halifax"]


# agent_system.v2 teaches these two intents (see its "Choosing a tool" section); v1 does not know them.
PAY_WORDS = re.compile(r"\b(pay|pays|paid|salary|salaries|wages?|compensation|hourly rate|benefits)\b")
# Words a salary line uses, added to the search query so the cited quote is the pay sentence, not the intro.
PAY_QUERY_TERMS = "salary wage hour year"
LEARN_WORDS = re.compile(r"\b(study|learn|prepare|ready|upskill)\b")  # not "learning": company names
ROLE_PHRASE = re.compile(r"\bfor (?:more |my |the |a |an )?(?P<role>[a-z][a-z -]*?) "
                         r"(?:jobs?|roles?|positions?|careers?)\b")
NOT_A_ROLE = {"best", "top", "saved", "these", "those", "all", "any", "more", "other", "good", "better", "my",
              "the", "matched", "matching", "new"}


def role_from(question: str) -> str | None:
    """The role or profession named as "for <role> jobs/roles", e.g. "data" or "mechanical engineering"."""
    m = ROLE_PHRASE.search(question.lower())
    if not m:
        return None
    words = [w for w in m["role"].split() if w not in NOT_A_ROLE]
    return " ".join(words) or None


def route_question(question: str, version: int = 1) -> tuple[str, dict, str]:
    """Pick (tool, args, why) from keywords in the user's question only (never from posting text).

    `version` is the agent_system prompt version. Version 2+ adds the rules its prompt teaches: pay
    questions go to search_postings, learn/study/ready questions to skill_gaps with a role filter.
    Version 1 keeps its original rules so its eval baseline can be reproduced.
    """
    q = question.lower()
    status = next((s for s in STATUS_WORDS if re.search(rf"\b{s}\b", q)), None)
    if status is None and re.search(r"\bsave\b", q):
        status = "saved"
    if status and re.search(r"\b(mark|set|move|change|update|save)\b", q):
        target = re.sub(r"\b(please|mark|set|move|change|update|save|the|job|as|to|my|application|for|"
                        + "|".join(STATUS_WORDS) + r")\b", " ", q)
        return ("update_application", {"posting_query": " ".join(target.split()), "status": status},
                "You asked to change an application status.")
    if version >= 2 and PAY_WORDS.search(q):
        return ("search_postings", {"query": f"{question} {PAY_QUERY_TERMS}"},
                "Pay is stated in the posting text, so search the postings.")
    gap_intent = re.search(r"\bgaps?\b|missing|should i learn|skills? (do|am) i|what to learn|improve my", q)
    if version >= 2 and (gap_intent or LEARN_WORDS.search(q)):
        role = role_from(question)
        return ("skill_gaps", {"role": role} if role else {},
                f"You asked what to learn for {role} roles." if role
                else "You asked which skills you lack for your jobs.")
    if gap_intent:
        return ("skill_gaps", {}, "You asked which skills you lack for your jobs.")
    if re.search(r"\bwhy\b|explain|how good|how well|fit for|match for|am i a fit", q):
        return ("explain_match", {"posting_query": question},
                "You asked about the fit for one job.")
    if re.search(r"\b(jobs?|roles?|positions?|openings?)\b", q) and re.search(
            r"\b(find|show|list|which|what|any|top|best|match|in|remote|hybrid)\b", q) and not re.search(
            r"mention|require|say about|offer[s]?\b", q):
        args: dict = {"query": question}
        city = next((c for c in CITY_WORDS if c in q), None)
        if city:
            args["city"] = city.capitalize()
        mode = next((m for m in ("remote", "hybrid", "onsite") if m in q), None)
        if mode:
            args["work_mode"] = mode
        return ("search_jobs", args, "You asked for jobs that fit your profile and filters.")
    return ("search_postings", {"query": question},
            "The question is about what postings say, so search their text.")


def agent_step(user: str, version: str | int = 1) -> dict:
    """First step routes the question to one tool; once a tool result is in the prompt, answer from the last one."""
    question = _tag(user, "question")
    results = re.findall(r'<tool_result tool="(\w+)">(.*?)</tool_result>', user, re.S)
    if not results:
        tool, args, why = route_question(question, int(str(version).lstrip("v") or 1))
        return {"action": "tool", "tool": tool, "args": args, "why": why}
    tool, payload = results[-1]
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        data = {}
    return {"action": "final", **_final_from(tool, data)}


FIT_WORD = {"strong": "Strong", "possible": "Possible", "weak": "Weak"}
ELIGIBILITY_WORDS = {"PASS": "eligible", "UNKNOWN": "needs your answer on a requirement", "FAIL": "blocked"}
SCOPE_WORDS = {"saved": "your saved jobs", "top": "your top jobs", "given": "these jobs"}


def _job_line(item: dict) -> str:
    """One job of a list: "title · company · Strong" (plus "Remote" for a remote job). No raw fit scores."""
    parts = [item["title"], item["company"]] + (["Remote"] if item.get("work_mode") == "remote" else [])
    return "• " + " · ".join(parts + [FIT_WORD.get(item.get("fit_label", ""), item.get("fit_label", ""))])


def _final_from(tool: str, data: dict) -> dict:
    if data.get("error"):
        return {"answer": data["error"], "confidence": "low", "source_ids": []}
    if tool == "search_jobs":
        items = data.get("items", [])
        if not items:
            return {"answer": "", "confidence": "low", "source_ids": []}
        where = f" in {data['city']}" if data.get("city") else ""
        remote = " (remote jobs included)" if where and any(i.get("work_mode") == "remote" for i in items) else ""
        n = len(items)
        head = f"{n} job{'s' if n != 1 else ''} match{'es' if n == 1 else ''} you{where}{remote}:"
        return {"answer": "\n".join([head] + [_job_line(i) for i in items]),
                "confidence": "high", "source_ids": [i["posting_id"] for i in items]}
    if tool == "explain_match":
        if not data.get("posting_id"):
            return {"answer": "", "confidence": "low", "source_ids": []}
        which = "Your top job, " if data.get("top_of_feed") else ""
        fit = FIT_WORD.get(data["fit_label"], data["fit_label"])
        eligible = ELIGIBILITY_WORDS.get(data["eligibility"], data["eligibility"])
        reasons = [f"• {r['text'].rstrip('.')}." for r in data.get("reasons", [])[:3]]
        missing = ", ".join(data.get("missing_skills", [])[:5]) or "none"
        lines = [f"{which}{data['title']} at {data['company']}: {fit} fit, {eligible}.", *reasons,
                 f"Missing skills: {missing}.", "This is fit, not a hiring probability."]
        return {"answer": "\n".join(lines), "confidence": "medium", "source_ids": [data["posting_id"]]}
    if tool == "search_postings":
        hits = data.get("hits", [])
        if not hits:
            return {"answer": "", "confidence": "low", "source_ids": []}
        top = hits[0]
        return {"answer": f"{top['title']} says: \"{top['quote']}\"", "confidence": "medium",
                "source_ids": [h["posting_id"] for h in hits[:3]]}
    if tool == "skill_gaps":
        items = data.get("items", [])
        scope = f" for {data['role']} roles" if data.get("role") else ""  # role is only set by v2 routing
        if not items and data.get("posting_ids") and not data.get("role"):
            # The tool checked jobs and found nothing missing: that is an answer, not a "couldn't find".
            checked = data["posting_ids"][:5]
            return {"answer": f"No missing skills for {SCOPE_WORDS.get(data.get('scope'), 'your jobs')}: you have "
                              "every skill they ask for.", "confidence": "high", "source_ids": checked}
        if not items:
            return {"answer": "", "confidence": "low", "source_ids": []}
        # Built only from the tool result: each skill is named next to the jobs (cited sources) that ask for it.
        top = items[:5]
        source_ids = sorted({pid for i in top for pid in i["posting_ids"]})
        parts = [f"{i['skill']} ({', '.join(i.get('titles') or [])})" if i.get("titles")
                 else f"{i['skill']} ({i['job_count']} jobs)" for i in top]
        n = len(source_ids)
        return {"answer": f"Skill gaps{scope} in {n} job{'s' if n != 1 else ''}: " + "; ".join(parts) + ".",
                "confidence": "high", "source_ids": source_ids}
    if tool == "update_application":
        action = data.get("proposed_action")
        if not action and data.get("already"):  # the job already has that status: nothing to approve
            return {"answer": data["already"], "confidence": "high", "source_ids": [data["posting_id"]]}
        if not action and data.get("not_proposed"):  # the agent dropped a proposal nobody asked for
            return {"answer": data["not_proposed"], "confidence": "high", "source_ids": [data["posting_id"]]}
        if not action:
            return {"answer": "", "confidence": "low", "source_ids": []}
        # The summary only: ai.agent.guard_claims adds the one "press Approve" sentence.
        return {"answer": action["summary"], "confidence": "high", "source_ids": [action["args"]["posting_id"]]}
    return {"answer": "", "confidence": "low", "source_ids": []}


# ------------------------------------------------------------------ RAG + judges
def rag_answer(user: str) -> dict:
    """Quote the posting sentence sharing the most question words; no overlap means no_match."""
    question = _tag(user, "question").lower()
    words = {w for w in re.findall(r"[a-z+#]{3,}", question)} - {"the", "and", "does", "any", "what", "which",
                                                                 "posting", "postings", "job", "jobs", "about"}
    best = None
    for pid, title, body in re.findall(r'<posting id="(\d+)" title="([^"]*)">(.*?)</posting>', user, re.S):
        for sentence in re.split(r"(?<=[.!?])\s+|\n", body):
            score = sum(1 for w in words if w in sentence.lower())
            if score and (best is None or score > best[0]):
                best = (score, int(pid), title, sentence.strip())
    if best is None:
        return {"answer": "", "used_ids": [], "no_match": True}
    return {"answer": f"{best[2]}: \"{best[3]}\"", "used_ids": [best[1]], "no_match": False}


def judge_match(user: str) -> dict:
    """Rubric from data/labels/README.md, applied mechanically: must-skill coverage + required licences."""
    from ml.taxonomy import canonical_set

    profile = json.loads(_tag(user, "profile") or "{}")
    posting = json.loads(_tag(user, "posting") or "{}")
    skills = canonical_set(profile.get("skills", []))
    must = canonical_set(posting.get("must_skills", []))
    licences = " ".join(profile.get("licences", [])).lower()
    missing_licence = [lic for lic in posting.get("licences_required", [])
                       if not any(tok in licences for tok in re.findall(r"[a-z0-9.]{3,}", lic.lower()))]
    if missing_licence:
        return {"label": "not", "rationale": f"Missing required licence: {missing_licence[0]}."}
    cov = len(skills & must) / len(must) if must else 0.0
    label = "strong" if cov >= 0.66 else "possible" if cov >= 0.34 else "not"
    return {"label": label, "rationale": f"Must-have skill coverage is {cov:.0%}."}


_WORD = re.compile(r"[a-z0-9+#]+")


def rerank_judge(user: str) -> dict:
    """AI re-rank stand-in: score = 60 x must-skill coverage + 40 x best word overlap of the title with a target
    title. The quote is the first description line naming a skill the candidate has (else the title), copied
    verbatim so the substring check passes. Deterministic, so tests and CI can check the ordering."""
    from ml.taxonomy import canonical_set

    profile = json.loads(_tag(user, "profile") or "{}")
    posting = json.loads(_tag(user, "posting") or "{}")
    reqs = posting.get("requirements") or {}
    skills = canonical_set([s[0] if isinstance(s, list) else s for s in profile.get("skills", [])])
    asked = canonical_set(reqs.get("must_skills") or reqs.get("nice_skills") or [])
    have = sorted(skills & asked)
    cov = len(have) / len(asked) if asked else 0.0
    title = set(_WORD.findall(str(posting.get("title", "")).lower()))
    overlap = max([len(title & set(_WORD.findall(t.lower()))) / len(title | set(_WORD.findall(t.lower())))
                   for t in profile.get("target_titles", []) if t] or [0.0])
    score = round(60 * cov + 40 * overlap)
    quote = str(posting.get("title", "")).strip()
    for line in str(posting.get("description", "")).splitlines():
        line = line.strip(" -*\t")
        if len(line) >= 8 and any(re.search(rf"\b{re.escape(s)}\b", line, re.I) for s in have):
            quote = line[:150]
            break
    if asked:
        named = f": {', '.join(have[:3])}." if have else "."
        reason = f"You have {len(have)} of {len(asked)} skills it asks for{named}"
    else:
        reason = "It lists no skills, so the title decided."
    return {"score": score, "reason": reason, "quote": quote}


def judge_answer(user: str) -> dict:
    answer = _tag(user, "answer").lower()
    sources = _tag(user, "sources").lower()
    grounded = bool(answer) and any(w in sources for w in re.findall(r"[a-z]{5,}", answer)[:10])
    return {"grounded": grounded, "rationale": "Checked word overlap with the sources."}


_STOP = {"this", "that", "with", "from", "your", "have", "which", "about", "there", "their", "these", "match",
         "matches", "role", "roles", "jobs", "posting", "postings", "would", "could", "should", "found"}


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#$.]{4,}", text.lower()) if w not in _STOP}


def judge_faithfulness(user: str) -> dict:
    """Deterministic stand-in: a claim is supported when most of its content words appear in the sources."""
    answer, sources, question = _tag(user, "answer"), _tag(user, "sources").lower(), _tag(user, "question")
    claims = []
    for part in re.split(r"(?<=[.!?;])\s+|\n+", answer):
        words = _content_words(part)
        if not words:
            continue
        covered = sum(1 for w in words if w.strip(".") in sources) / len(words)
        claims.append({"claim": part.strip()[:200], "supported": covered >= 0.5})
    relevant = bool(_content_words(question) & _content_words(answer)) or bool(claims)
    return {"claims": claims, "relevant": relevant}


def role_suggest(user: str) -> dict:
    """"Roles you might also fit" stand-in: the taxonomy's candidates in their order, each with a fixed reason.
    Deterministic, so the LLM path gives the same roles as the taxonomy on the fake provider."""
    try:
        candidates = json.loads(_tag(user, "candidates") or "[]")
    except json.JSONDecodeError:
        candidates = []
    return {"roles": [{"title": str(t), "why": "Next to the skills and roles on your profile."}
                      for t in candidates if isinstance(t, str)][:6]}
