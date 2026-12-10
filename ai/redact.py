"""Remove personal data from CV text before it reaches any LLM. Plain regexes plus one name heuristic.

Removed (each replaced by a tag such as [NAME] and counted):
  name         the person's name, found in the header block (see `detect_name`), in "First/Last Name:" fields,
               or after a sign-off, and referees' names under a References heading
  email        any email address, also one the PDF parser split with a space or line break
  url          links with or without http(s)://: LinkedIn, GitHub, GitLab, Behance, portfolio sites (.dev, .me ...)
  handle       social handles: "@someone", "GitHub: someone", "Twitter: someone"
  dob          date of birth ("DOB: 1990-03-12", "Born March 12, 1990", "Né le ...", "Fecha de nacimiento: ...")
               and "Age: 34"
  phone        North American, international (+44 ..., 0044 ...) and UK local numbers, any number after
               "Phone:"/"Mob:", and any run of 10 to 13 digits
  id_number    SIN/SSN-like numbers, passport, licence, certificate and health card numbers
  address      street addresses (also numbered streets: "130th St NE", and street-first: "Calle Mayor 14",
               "14 rue ..."), apartment/unit numbers, PO boxes
  postal_code  Canadian postal codes, US ZIP codes, and any code after "Postcode:"/"ZIP:"/"PIN:"
Kept on purpose, because matching needs them: city and province, job titles, companies, skills, dates of work,
credentials such as "RN" or "P.Eng.".

Optional second pass (REDACT_SECOND_PASS=llm, default off): after the rules, a tiny local Ollama model
(REDACT_LLM_MODEL, qwen2.5:0.5b) reads the already-redacted text and lists person names; each one it names that
is really in the text is replaced by [NAME] too. Only names: in the X23 bench (docs/EXPERIMENTS.md) its other
types added nothing the rules miss and touched cities and credentials. It fails open: no server, a timeout or
invalid JSON leaves the rules' output as it is. REDACT_LLM_SCOPE=lines (default cv) sends the model only the
lines that may still hold a name (`candidate_lines`, X24); the names it finds are replaced in the whole text.

This is a heuristic, not a guarantee. Check a CV on your own laptop with `python -m ai.redact <file>`.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from functools import lru_cache

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- contact patterns
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# The same email broken by the PDF parser: "name@ mail.com", "name@mail\n.com". Only common endings, so the
# space can't swallow the next word.
EMAIL_BROKEN = re.compile(r"[A-Za-z0-9._%+-]+\s?@\s?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\s?\.\s?"
                          r"(?:com|net|org|edu|gov|ca|in|co|uk|us|io|info|biz|me)\b")

_LINK_END = r"[^\s|,;<>()\[\]]+"  # a link runs until a space or a separator a CV puts between contact items
_PROFILE_HOSTS = (r"linkedin\.com|github\.com|gitlab\.com|bitbucket\.org|behance\.net|dribbble\.com|twitter\.com|"
                  r"x\.com|instagram\.com|facebook\.com|medium\.com|kaggle\.com|stackoverflow\.com|youtube\.com|"
                  r"tiktok\.com|threads\.net|t\.me|wa\.me")
URL = re.compile(
    r"https?://" + _LINK_END                                                  # any link with a scheme
    + r"|\bwww\." + _LINK_END                                                 # www.anything
    + r"|\b(?:[\w-]+\.)*(?:" + _PROFILE_HOSTS + r")/" + _LINK_END             # profile sites, scheme-less
    + r"|\b[\w-]+\.github\.io(?:/" + _LINK_END + r")?",                       # GitHub Pages
    re.IGNORECASE,
)
# Personal-site endings. Lowercase only and no ".io"/".com": "Socket.io" and "Amazon.com" are not personal links.
PORTFOLIO = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:dev|me|site|page|xyz|design|art|blog|portfolio|studio|website|online)"
                       r"\b(?:/" + _LINK_END + r")?")
# "portfolio.janedoe.com": a personal first label makes any ending a personal site (lowercase, like PORTFOLIO).
PERSONAL_HOST = re.compile(r"\b(?:portfolio|resume|cv|blog|about|me)\.[a-z0-9-]+\.[a-z]{2,6}\b"
                           r"(?:/" + _LINK_END + r")?")
WEB_LABEL = re.compile(r"\b((?:Portfolio|Website|Personal site|Homepage|Blog|Web)\s*:\s*)(?!\[)(\S+)", re.IGNORECASE)

HANDLE_LABEL = re.compile(r"\b((?:GitHub|GitLab|Twitter|Instagram|Facebook|Telegram|Discord|Skype|Mastodon|Bluesky|"
                          r"TikTok|Threads|Behance|Dribbble|Medium|Kaggle|LinkedIn)\s*:\s*)(?!\[)@?[\w.-]+",
                          re.IGNORECASE)
AT_HANDLE = re.compile(r"(?<![\w@.])@[A-Za-z0-9_][A-Za-z0-9_.]{1,29}\b")

_MONTH = (r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
          r"|janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre"
          r"|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)")
_DATE = (r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"                                  # 12/03/1990, 03.12.1990
         r"|\d{4}[/.-]\d{1,2}[/.-]\d{1,2}"                                     # 1990-03-12
         r"|(?:\d{1,2}(?:st|nd|rd|th|er)?\s+(?:de\s+)?)?" + _MONTH          # 12 March 1990, 1er mai 1990,
         + r"(?:\s+\d{1,2}(?:st|nd|rd|th)?)?,?\s+(?:de\s+)?\d{4})")              # 12 de marzo de 1990
DOB = re.compile(r"\b(?:Date\s+of\s+birth|Birth\s*date|Birthday|D\.?O\.?B\.?|Born(?:\s+on)?"
                 r"|N[ée]e?(?:\(e\))?\s+le|Date\s+de\s+naissance"                        # French
                 r"|Fecha\s+de\s+nacimiento|F\.\s*de\s+nac\.?|Nacid[oa]\s+el)"          # Spanish
                 r"(?:\s+(?:is|was))?\s*[:-]?\s*" + _DATE
                 + r"|\bAge\s*:\s*\d{1,3}\b", re.IGNORECASE)

PHONE_INTL = re.compile(r"(?:\(\+\d{1,3}\)|\+\d{1,3}|\b00\d{1,3})(?:[ .-]*\(?\d{1,5}\)?){2,6}")
PHONE = re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")
# UK-style local numbers with no "+44" and no label: 0 + 10 digits as "07700 900123", "020 7946 0958", "0161 496 0000"
PHONE_UK = re.compile(r"(?<![\w.+-])0(?:\d{4}\s?\d{6}|\d{2}\s\d{4}\s\d{4}|\d{3}\s\d{3}\s\d{4})(?![\w.-])")
# 10 to 13 digits in one run: a phone with its country or trunk prefix and no spaces ("09876543210"). Matching
# never needs a number that long (years have 4 digits, salaries have commas).
PHONE_RUN = re.compile(r"(?<![\w.,])\+?\d{10,13}(?![\w.,]\d|\w)")
PHONE_LABEL = re.compile(r"\b((?:Phone|Tel|Telephone|Mobile|Mob|Cell|Cellphone|WhatsApp|Contact|Ph|M(?=\s*:))\.?"
                         r"\s*(?:No\.?|number|#)?\s*[:.]?\s*)"
                         r"(\(?\+?\d[\d ().-]{5,}\d)", re.IGNORECASE)

ID_LABEL = re.compile(r"(?:\b(?:SIN|SSN)|(?i:\bSocial\s+(?:Insurance|Security)\s+(?:Number|No\.?)|\bPassport\s*"
                      r"(?:Number|No\.?|#)?|\bDriver'?s?\s+Licen[cs]e\s*(?:Number|No\.?|#)?|\bHealth\s+Card\s*"
                      r"(?:Number|No\.?)?))\s*[:#]?\s*[A-Z]{0,2}\d[\d -]{4,}\d")
# "Certificate License Number: WA-83721654", "Licence No. ENG-531879", "Registration #: 12345678"
LICENCE_NUMBER = re.compile(r"(?i:(\b(?:licen[cs]e|certificate|certification|registration|permit)\s*"
                            r"(?:number|no\.?|#)\s*(?:is\s*)?[:#]?\s*))"
                            r"(?:[A-Z]{1,5}[- ]){0,2}\d[\d-]{1,}\d")
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
SIN = re.compile(r"\b\d{3}[ -]?\d{3}[ -]?\d{3}\b")  # only counted when it passes the Luhn check SINs use

STREET_SUFFIX = (r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Crescent|Cres|"
                 r"Court|Ct|Place|Pl|Terrace|Ter|Parkway|Pkwy|Circle|Cir|Trail|Trl|Square|Sq|Highway|Hwy)")
_SP = r"[^\S\n]+"  # spaces on one line: an address never runs across lines ("2024\n\nREFERENCES\nDr. ...")
ADDRESS = re.compile(
    r"\b(?:(?:Unit|Apt|Suite)[^\S\n]*\d+[A-Za-z]?,?[^\S\n]*|\d+[A-Za-z]?-)?\d{1,6}[A-Za-z]?" + _SP
    + r"(?:(?:[A-Z][A-Za-z'.-]*|\d{1,4}(?:st|nd|rd|th)?)" + _SP + r"){1,4}"   # "Maple", "4th", "130th", "6"
    + STREET_SUFFIX + r"\b\.?(?:" + _SP + r"(?:East|West|North|South|NE|NW|SE|SW|E|W|N|S)\b)?"
)
_STREET_FIRST = (r"(?i:Calle|C/|Avenida|Avda\.|Av\.|Carrera|Cra\.|Paseo|Camino|Rue|Chemin|Boulevard|Boul\.|Rang|"
                 r"All[ée]e|Impasse)")
_STREET_NAME = r"(?:(?:de|del|la|las|los|du|des|le|d['’])[^\S\n]*)*[A-ZÁÉÍÓÚÑÈÊÎÔ][\w'’.-]*"
ADDRESS_STREET_FIRST = re.compile(
    r"\b" + _STREET_FIRST + _SP + _STREET_NAME + r"(?:" + _SP + _STREET_NAME + r"){0,3}" + _SP
    + r"(?:No\.?[^\S\n]*|#[^\S\n]*)?\d{1,5}"
    r"[A-Za-z]?\b"                                                                          # Calle Falsa 123
    r"|\b\d{1,5}[A-Za-z]?(?:-\d{1,4})?,?" + _SP + _STREET_FIRST + _SP + _STREET_NAME    # 88 rue Sainte-Catherine
    + r"(?:" + _SP + _STREET_NAME + r")*",
)
UNIT = re.compile(r"\b(?:Apt|Apartment|Unit|Suite)\.?\s*#?\d+[A-Za-z]?(?=\s*,)")  # "Apt 4B," after the street
PO_BOX = re.compile(r"\bP\.?\s?O\.?\s*Box\s*\d+", re.IGNORECASE)
POSTAL_LABEL = re.compile(r"(?i:\b((?:postal\s*code|post\s*code|zip(?:\s*code)?|pin\s*code|pin)\s*[:#]?\s*))"
                          r"(\d{5,6}(?:-\d{4})?|[A-Z]\d[A-Z]\s?\d[A-Z]\d)\b")
POSTAL_CODE = re.compile(r"\b[A-CEGHJ-NPR-TVXY]\d[A-CEGHJ-NPR-TV-Z]\s?\d[A-CEGHJ-NPR-TV-Z]\d\b"
                         r"|(?<=\b[A-Z]{2}\s)\d{5}(?:-\d{4})?\b")  # Canada, or "NY 10001" in the US

# ---------------------------------------------------------------- name heuristic
HEADINGS = {
    "summary", "professional summary", "profile", "professional profile", "about", "about me", "objective",
    "career objective", "experience", "work experience", "professional experience", "employment",
    "employment history", "work history", "education", "skills", "technical skills", "core competencies",
    "qualifications", "projects", "certifications", "certificates", "licences", "licenses", "languages",
    "publications", "awards", "volunteer", "volunteering", "volunteer experience", "interests", "references",
    "contact", "training", "achievements",
}
TITLES = {"resume", "résumé", "cv", "curriculum vitae", "curriculum"}
HONORIFIC = re.compile(r"^(?:Dr|Mr|Mrs|Ms|Miss|Mx|Prof)\.?\s+", re.IGNORECASE)
NAME_LABEL = re.compile(r"^\s*(?:full\s+)?name\s*[:\-–]\s*(.+)$", re.IGNORECASE)
# Forms split the name: "First Name: Grace" / "- **Last Name:** Okafor". Group 1 is the label, group 2 the value.
NAME_PART = re.compile(r"^([\s*#>•\-|]*(?:(?:first|given|last|family|middle)\s+name|surname)[\s*|]*[:\-–|][\s*|]*)"
                       r"([^\W\d_]+(?:[-'’][^\W\d_]+)*(?: [^\W\d_]+(?:[-'’][^\W\d_]+)*)?)(?=[\s*|]*$)",
                       re.IGNORECASE | re.MULTILINE)
DECORATION = "*_#>•▪●■◆=~`\"'“”"  # markdown bold, bullets and quotes around a header name: "**Grace Okafor**"
PARTICLES = {"de", "da", "del", "della", "der", "di", "do", "dos", "du", "la", "le", "van", "von", "bin", "al",
             "los", "las", "dal", "dei", "degli", "ibn", "bint", "ter", "ten", "den", "zu"}
# Words that end the name: credentials and province codes ("Grace Okafor RN", "Ana Demo ON").
STOP_TOKENS = {"rn", "bscn", "msw", "rsw", "phd", "md", "mba", "msc", "bsc", "ba", "ma", "cpa", "oct", "eit",
               "p.eng", "peng", "jr", "sr", "ii", "iii", "ccfp", "c.psych", "on", "qc", "bc", "ab", "mb", "sk",
               "ns", "nb", "nl", "pe", "yt", "nt", "nu",
               # contact labels end the name too: "GRACE OKAFOR Mobile ..." -> Grace Okafor; "Email Address" -> none
               "email", "e-mail", "mail", "address", "phone", "mobile", "mob", "tel", "telephone", "contact"}
# If the first line holds one of these, it is a job title or a heading, not a name ("Data Analyst").
NOT_A_NAME = {"analyst", "engineer", "developer", "manager", "designer", "scientist", "nurse", "teacher",
              "consultant", "specialist", "coordinator", "assistant", "director", "officer", "technician",
              "administrator", "accountant", "architect", "therapist", "physician", "electrician", "intern",
              "student", "graduate", "data", "software", "senior", "junior", "lead", "principal", "head", "chief",
              "summary", "profile", "contact", "experience", "education", "skills", "objective", "professional",
              "portfolio", "page", "cover", "letter", "resume", "résumé", "curriculum", "vitae",
              # Job-title and field words. Common surnames that are also jobs (Baker, Cook, Mason, Porter, Taylor,
              # Carter, Hunter, Butler, Fisher, Marshall) are left out on purpose: they are names too.
              "associate", "representative", "advocate", "chef", "executive", "sales", "business", "development",
              "service", "services", "customer", "client", "construction", "hr", "instructor", "supervisor",
              "engineering", "fitness", "agent", "patient", "information", "technology", "vice", "president",
              "media", "relations", "clerk", "account", "accounts", "finance", "financial", "trainer", "rep",
              "healthcare", "worker", "digital", "social", "attendant", "public", "aide", "inspector",
              "recruiter", "controller", "aviation", "general", "operations", "marketing", "banking", "teller",
              "cashier", "receptionist", "secretary", "auditor", "bookkeeper", "paralegal", "lawyer", "attorney",
              "pharmacist", "dietitian", "paramedic", "caregiver", "driver", "operator", "mechanic", "machinist",
              "welder", "plumber", "laborer", "labourer", "foreman", "superintendent", "planner", "buyer",
              "merchandiser", "stylist", "bartender", "barista", "housekeeper", "janitor", "custodian", "security",
              "programmer", "tester", "owner", "founder", "ceo", "cfo", "cto", "coo", "vp", "editor", "writer",
              "journalist", "producer", "photographer", "illustrator", "animator", "apprentice", "volunteer",
              "tutor", "professor", "lecturer", "educator", "counselor", "counsellor", "psychologist", "surgeon",
              "dentist", "hygienist", "pilot", "dispatcher", "logistics", "warehouse", "retail", "banker",
              "underwriter", "broker", "realtor", "estimator", "surveyor", "drafter", "technologist",
              "researcher", "human", "resources", "talent", "acquisition", "support", "helpdesk", "network",
              "systems", "cloud", "devops", "frontend", "backend", "payroll", "office", "project", "program",
              "product", "quality", "safety", "medical", "clinical", "legal", "compliance", "insurance", "claims",
              "procurement", "purchasing", "logistic", "production", "manufacturing", "maintenance",
              "facilities", "hospitality", "culinary", "kitchen", "catering", "automotive",
              "agriculture", "communications", "creative", "graphic", "fashion", "apparel",
              "accounting", "audit", "tax", "treasury", "investment", "credit", "loan", "mortgage", "nursing",
              "registered", "certified", "licensed", "trainee", "entry", "level", "staff",
              "freelance", "contract", "contractor", "application", "employment", "job", "form", "government",
              "management", "ecommerce"}
NAME_TOKEN = re.compile(r"^[^\W\d_]+(?:[-'’][^\W\d_]+)*$")  # letters, accents, hyphens: "Marie-Claire", "O'Neil"
INITIAL = re.compile(r"^[^\W\d_]\.?$")
SIGNOFF = (r"(?:(?:best|kind|warm|warmest)\s+regards|regards|sincerely|yours\s+(?:truly|sincerely)|thanks|"
           r"thank\s+you|cheers|best|respectfully|signed)")
SIGNOFF_LINE = re.compile(r"^\W*" + SIGNOFF + r"\W*$", re.IGNORECASE)
SIGNOFF_WITH_NAME = re.compile(r"^(\W*" + SIGNOFF + r"[\s,.:-]+)(.+?)\s*$", re.IGNORECASE)


def _is_heading(line: str) -> bool:
    return line.strip().strip(":").strip().lower() in HEADINGS


def _header(lines: list[str], max_lines: int = 8) -> list[int]:
    """Indexes of the header block: the first non-empty lines before the first section heading."""
    out: list[int] = []
    for i, line in enumerate(lines):
        if _is_heading(line) or len(out) >= max_lines:
            break
        if line.strip():
            out.append(i)
    return out


NAME_SEPARATOR = re.compile(r"(\s*(?:[|·•,;(]|\t|\s{2,}|\s[-–—]\s))")
TITLE_PREFIX = re.compile(r"^\W*(?:resume|résumé|cv|curriculum[\s-]+vitae)\b\W*(?:of\b|for\b)?\W*", re.IGNORECASE)


def _scan(segment: str, tokens: list[str], continuing: bool = False) -> list[str]:
    """Add the name words at the start of segment to tokens; stop at the first word that can't be part of it."""
    segment = re.sub(r"(?<=[^\W\d_])\.(?=[^\W\d_])", ". ", segment)  # "K.RAVI" -> "K. RAVI": an initial + a name
    for word in segment.split():
        low = word.lower().rstrip(".")
        if word.lower() in STOP_TOKENS or low in STOP_TOKENS:
            if tokens:
                break
            continue  # before the name it is part of it: "Md." (Mohammad) is not the MD credential here
        if INITIAL.match(word) or word in PARTICLES:
            continue  # a middle initial or "van"/"de": part of the name, but never matched on its own
        if not NAME_TOKEN.match(word) or not word[0].isupper() or (continuing and low in NOT_A_NAME):
            break  # an email, a digit, a lowercase word: the name has ended
        tokens.append(word)
    return tokens


def _name_tokens(candidate: str) -> list[str]:
    """Name tokens at the start of a line, e.g. "Dr. Grace A. Okafor, RN | Winnipeg" -> ["Grace", "Okafor"].
    A first name cut off by a wide gap ("GRACE   OKAFOR", common in PDF text) continues into the next piece."""
    pieces = NAME_SEPARATOR.split(candidate.strip().strip(DECORATION).strip())
    tokens = _scan(HONORIFIC.sub("", pieces[0].strip(DECORATION)), [])
    if len(tokens) == 1 and len(pieces) > 2 and not pieces[1].strip():  # only whitespace between the two
        _scan(pieces[2].strip(DECORATION), tokens, continuing=True)
        del tokens[4:]
    if not 2 <= len(tokens) <= 4 or any(t.lower() in NOT_A_NAME for t in tokens):
        return []
    return tokens


def detect_name(text: str) -> list[str]:
    """The person's name, read from the header block: a "Name: ..." line, else the first line that is not a
    document title like "Resume". Returns its tokens (2 to 4 words, no initials), or [] if it doesn't look like
    a name, so a job title on the first line ("Data Analyst") is never taken for one."""
    lines = text.splitlines()
    header = [lines[i] for i in _header(lines)]
    for line in header:
        label = NAME_LABEL.match(line)
        if label:
            return _name_tokens(label.group(1))
    parts = _name_tokens(" ".join(m.group(2) for m in NAME_PART.finditer(text)))  # "First Name:" + "Last Name:"
    if parts:
        return parts
    for line in header:
        rest = TITLE_PREFIX.sub("", line, count=1) if TITLE_PREFIX.match(line) else line  # "CURRICULUM VITAE OF ..."
        if not rest.strip():
            continue  # the line was only a document title: the name is on the next one
        return _name_tokens(rest)
    return []


def _redact_name(text: str, tokens: list[str]) -> tuple[str, int]:
    """Replace the name. A first name alone ("Jordan", "Grace", "Sage") is only removed where it can only mean
    the person: in the header block and in a sign-off. In the rest of the CV only the full name, two of its
    words, "G. Okafor", "Okafor, Grace" or "Ms. Okafor" are removed, so "Jordan River Foundation" or "Sage 50"
    stay."""
    if not tokens:
        return text, 0
    esc = [re.escape(t) for t in tokens]
    gap = r"\s+(?:(?:[^\W\d_]\.?|" + "|".join(sorted(PARTICLES)) + r")\s+)*"  # middle initials or particles
    sequences = [esc] + [[a, b] for i, a in enumerate(esc) for b in esc[i + 1:]]  # full name, then every pair
    patterns = sorted({gap.join(s) for s in sequences}, key=len, reverse=True)
    particles = r"(?:(?:" + "|".join(sorted(PARTICLES)) + r")\s+)*"
    patterns += [particles + esc[-1] + r",\s*" + esc[0],                               # (de la) Cruz, Lucía
                 re.escape(tokens[0][0]) + r"\.\s*(?:[^\W\d_]\.\s*)*" + esc[-1]]        # G. Okafor
    title = r"(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?\s+"
    # Never inside a tag already written: a "name" read from a label line ("Email Address") would turn
    # "[EMAIL]" into "[[NAME]]".
    full = re.compile(r"(?<![\w\[-])(?:(?:" + title + r")?(?:" + "|".join(patterns) + r")"  # (Dr.) Leah Morgan
                      + r"|" + title + r"(?:" + "|".join(esc) + r"))(?![\w\]-])",          # Ms. Okafor
                      re.IGNORECASE)
    text, total = full.subn("[NAME]", text)

    single = re.compile(r"(?<![\w\[-])(?:" + "|".join(esc) + r")(?![\w\]-])", re.IGNORECASE)
    only_name = re.compile(r"^(?:\s*(?:\[NAME\]|" + "|".join(esc) + r"|[^\W\d_]\.)\s*)+$", re.IGNORECASE)
    lines = text.split("\n")
    for i in _header(lines):
        lines[i], n = single.subn("[NAME]", lines[i])
        total += n
    for i, line in enumerate(lines):
        same_line = SIGNOFF_WITH_NAME.match(line)
        if i > 0 and SIGNOFF_LINE.match(lines[i - 1]) and only_name.match(line):  # "Kind regards,\nGrace"
            lines[i], n = single.subn("[NAME]", line)
            total += n
        elif same_line and only_name.match(same_line.group(2)):                     # "Thanks, Grace"
            rest, n = single.subn("[NAME]", same_line.group(2))
            lines[i] = same_line.group(1) + rest
            total += n
    return "\n".join(lines), total


# Words that make a line's start an organisation, not a person ("Northgate Foods, HR office").
ORG_WORDS = {"inc", "inc.", "ltd", "ltd.", "llc", "corp", "corp.", "co", "co.", "group", "foods", "bank", "hospital",
             "university", "college", "school", "services", "solutions", "consulting", "foundation", "agency",
             "company", "partners", "technologies", "systems", "labs", "health", "centre", "center", "clinic",
             "office", "team", "department", "ministry", "city", "logistics", "media", "studio", "store", "stores"}
REFERENCE_HEADING = re.compile(r"^\W*(?:references?|referees?|r[ée]f[ée]rences|referencias)\W*$", re.IGNORECASE)


def _leading_name(line: str) -> list[str]:
    """Name tokens at the start of a line, 1 to 4 words (a sign-off or a referee line); [] otherwise."""
    candidate = re.split(r"\s*(?:[|·•,;(]|\t|\s{2,}|\s[-–—]\s)", line.strip(), maxsplit=1)[0]
    words = HONORIFIC.sub("", candidate).split()
    if not words or len(words) > 6 or _is_heading(candidate):
        return []
    tokens: list[str] = []
    for word in words:
        if INITIAL.match(word) or word.lower() in PARTICLES:
            continue
        if (not NAME_TOKEN.match(word) or not word[0].isupper()
                or word.lower() in NOT_A_NAME | STOP_TOKENS | ORG_WORDS):
            return []
        tokens.append(word)
    return tokens if 1 <= len(tokens) <= 4 else []


def _full_name_pattern(tokens: list[str]) -> re.Pattern:
    """The name as written, particles and initials allowed between its words: "Paul Ménard", "Lucía de la Cruz"."""
    gap = r"\s+(?:(?:[^\W\d_]\.?|" + "|".join(sorted(PARTICLES)) + r")\s+)*"
    return re.compile(r"(?<![\w-])(?:(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?\s+)?"
                      + gap.join(re.escape(t) for t in tokens) + r"(?![\w-])", re.IGNORECASE)


def _redact_people(text: str) -> tuple[str, int]:
    """Names the header heuristic can't see. (1) The first words of each line under a References heading are a
    referee's name ("Ms. Olivia Grant, Manager, ..."), removed on that line only (it may be a company).
    (2) A sign-off's name ("Sincerely,\nVictoria Hughes", "Thanks, Victoria") is removed; when it has two or
    more words it is also removed everywhere else, which catches a header name below a job title. A single
    first name is only removed in the sign-off itself, so "Victoria, BC" stays."""
    lines = text.split("\n")
    full_names: list[list[str]] = []
    total = 0
    in_refs = False
    for i, line in enumerate(lines):
        if REFERENCE_HEADING.match(line):
            in_refs = True
            continue
        if in_refs and (_is_heading(line) or line.strip().isupper() and len(line.strip()) > 3):
            in_refs = False
        if in_refs and line.strip():
            referee = _leading_name(line)
            if len(referee) >= 2:
                lines[i], n = _full_name_pattern(referee).subn("[NAME]", line, count=1)
                total += n
            continue
        tokens: list[str] = []
        if i > 0 and SIGNOFF_LINE.match(lines[i - 1]) and len(line.split()) <= 5:  # "Kind regards,\nAna Demo"
            tokens = _leading_name(line)
        else:
            same_line = SIGNOFF_WITH_NAME.match(line)
            # same-line sign-offs need a comma or dash ("Thanks, Ana"), so "Best Buy, Toronto" is a company
            if same_line and not SIGNOFF_LINE.match(line) and same_line.group(1).rstrip()[-1:] in {",", "-"}:
                name = _leading_name(same_line.group(2))
                if name and len(same_line.group(2).split()) <= 5:
                    lines[i], n = _full_name_pattern(name).subn("[NAME]", line, count=1)
                    total += n
                    if len(name) >= 2:
                        full_names.append(name)
                continue
        if tokens:
            lines[i], n = _full_name_pattern(tokens).subn("[NAME]", lines[i], count=1)
            total += n
            if len(tokens) >= 2:
                full_names.append(tokens)
    text = "\n".join(lines)
    for tokens in sorted(full_names, key=len, reverse=True):
        text, n = _full_name_pattern(tokens).subn("[NAME]", text)
        total += n
    return text, total


# ---------------------------------------------------------------- helpers
def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _luhn_ok(digits: str) -> bool:
    """The checksum every valid Canadian SIN passes; random 9-digit numbers mostly don't."""
    total = 0
    for i, ch in enumerate(digits):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def _sub(pattern: re.Pattern, tag: str, text: str, keep_label: bool = False, check=None) -> tuple[str, int]:
    """Replace every match with [TAG]. keep_label keeps group 1 (a label like "Phone: ") in front of the tag;
    check(match) can veto a match (digit counts, Luhn)."""
    count = 0

    def repl(m: re.Match) -> str:
        nonlocal count
        if check and not check(m):
            return m.group(0)
        count += 1
        return (m.group(1) if keep_label else "") + f"[{tag}]"

    return pattern.sub(repl, text), count


# A bare domain ("janedoe.com") is usually a company or a tool, so it is kept in running text. On a contact line,
# the one already holding a removed email, phone or link, it is the person's own site and is removed too.
CONTACT_TAG = re.compile(r"\[(?:EMAIL|PHONE|URL)\]")
BARE_DOMAIN = re.compile(r"(?<![\w@/.\[])(?:[a-z0-9-]+\.)+(?:com|ca|net|org|io|co|info|biz|us|uk)\b"
                         r"(?:/" + _LINK_END + r")?(?![\w@])")


def _redact_contact_domains(text: str) -> tuple[str, int]:
    count = 0

    def line(ln: str) -> str:
        nonlocal count
        if not CONTACT_TAG.search(ln):
            return ln
        ln, n = BARE_DOMAIN.subn("[URL]", ln)
        count += n
        return ln

    return "\n".join(line(ln) for ln in text.split("\n")), count


STEPS = [  # (count key, pattern, keep the label?, extra check)
    ("email", EMAIL, False, None),
    ("email", EMAIL_BROKEN, False, None),
    ("url", URL, False, None),
    ("url", PORTFOLIO, False, None),
    ("url", PERSONAL_HOST, False, None),
    ("url", WEB_LABEL, True, None),
    ("handle", HANDLE_LABEL, True, None),
    ("handle", AT_HANDLE, False, None),
    ("dob", DOB, False, None),
    ("phone", PHONE_INTL, False, lambda m: 8 <= len(_digits(m.group(0))) <= 15),
    ("phone", PHONE, False, None),
    ("phone", PHONE_UK, False, None),
    ("phone", PHONE_RUN, False, None),
    ("phone", PHONE_LABEL, True, lambda m: len(_digits(m.group(2))) >= 7),
    ("id_number", ID_LABEL, False, None),
    ("id_number", LICENCE_NUMBER, True, None),
    ("id_number", SSN, False, None),
    ("id_number", SIN, False, lambda m: _luhn_ok(_digits(m.group(0)))),
    ("address", ADDRESS, False, None),
    ("address", ADDRESS_STREET_FIRST, False, None),
    ("address", UNIT, False, None),
    ("address", PO_BOX, False, None),
    ("postal_code", POSTAL_LABEL, True, None),
    ("postal_code", POSTAL_CODE, False, None),
    ("name", NAME_PART, True, None),
]


# ---------------------------------------------------------------- optional second pass: a tiny local model
SECOND_PASS_SYSTEM = (
    "You find personal data in a CV so it can be removed. Return JSON only, in this shape: "
    '{"pii": [{"type": "name", "text": "..."}]}. Types: name (any person\'s name), email, phone, url (personal '
    "links and profiles), handle (social media usernames), address (street, unit, PO box), postal_code, dob "
    "(date of birth or age), id_number (SIN, SSN, passport or licence numbers). Copy each text exactly as it "
    "appears in the CV. Do NOT list job titles, companies, schools, cities, provinces, skills, credentials or "
    "work dates."
)


def parse_pii_json(reply: str) -> list[dict] | None:
    """The {"type", "text"} items of a model reply, or None if it holds no JSON of that shape. A ```json fence,
    a <think> block or text around the object is tolerated; a bare list is accepted too."""
    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()
    match = re.search(r"[\[{].*[\]}]", reply, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        data = data.get("pii", data.get("entities"))
    if not isinstance(data, list):
        return None
    return [d for d in data if isinstance(d, dict)]


def whole_word_pattern(value: str) -> re.Pattern:
    """value as a whole word: "R" never matches inside "Rust"."""
    left = r"(?<!\w)" if value[0].isalnum() else ""
    right = r"(?!\w)" if value[-1].isalnum() else ""
    return re.compile(left + re.escape(value) + right)


def _ask_local_model(text: str, model: str | None = None, options: dict | None = None) -> str:
    """One call to Ollama's native chat endpoint, on the settings' model, temperature 0, JSON mode. The bench
    passes model and extra options (e.g. num_gpu 0) to compare quantizations; the app passes neither."""
    import httpx

    from backend.app.config import get_settings

    s = get_settings()
    body = {"model": model or s.REDACT_LLM_MODEL, "stream": False, "format": "json", "think": False,
            "keep_alive": KEEP_ALIVE,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 768, **(options or {})},
            "messages": [{"role": "system", "content": SECOND_PASS_SYSTEM}, {"role": "user", "content": text}]}
    url = _ollama_url(s) + "/api/chat"
    return _chat(httpx, url, body, s.REDACT_LLM_TIMEOUT_S)


def _chat(httpx, url: str, body: dict, timeout: float) -> str:
    r = httpx.post(url, json=body, timeout=timeout)
    if r.status_code == 400 and "think" in r.text:  # a model without a thinking switch
        body.pop("think")
        r = httpx.post(url, json=body, timeout=timeout)
    r.raise_for_status()
    return r.json()["message"]["content"]


KEEP_ALIVE = "24h"  # the local model stays loaded between CVs
_DOWN_PAUSE_S = 20.0  # after a failure, skip the second pass this long (rules-only, no wait, no retry storm)
_down_until = 0.0
_bedrock_provider = None


def _mark_down() -> None:
    global _down_until
    _down_until = time.monotonic() + _DOWN_PAUSE_S


def _ollama_url(s) -> str:
    return (s.REDACT_LLM_BASE_URL or "http://localhost:11434").rstrip("/").removesuffix("/v1")


def _provider_name() -> str:
    """REDACT_LLM_PROVIDER: ollama (local, default) | bedrock (the AWS account's own Bedrock). Anything else is
    refused: the CV text is never sent to a provider the redaction was not configured for."""
    from backend.app.config import get_settings

    name = get_settings().REDACT_LLM_PROVIDER.strip().lower()
    if name not in {"ollama", "bedrock"}:
        log.warning("REDACT_LLM_PROVIDER=%r is not ollama or bedrock: second pass skipped", name)
        return ""
    return name


def _ask_bedrock(text: str, model: str | None = None) -> str:
    """The same prompt through ai.llm.BedrockProvider (Converse), in REDACT_BEDROCK_REGION. Credentials come from
    the instance role; no other provider is ever tried."""
    global _bedrock_provider
    from ai.contracts import LLMRequest
    from ai.llm import BedrockProvider
    from backend.app.config import get_settings

    s = get_settings()
    want = (model or s.REDACT_LLM_MODEL, s.REDACT_BEDROCK_REGION, s.REDACT_LLM_TIMEOUT_S)
    if _bedrock_provider is None or _bedrock_provider[0] != want:
        _bedrock_provider = (want, BedrockProvider(want[0], want[1], want[2], max_tokens=768, max_retries=0))
    req = LLMRequest(prompt_name="redact_second_pass", prompt_version="1",
                     system=SECOND_PASS_SYSTEM, user=text, temperature=0.0, json_schema={"type": "object"})
    return _bedrock_provider[1].complete(req).text


def _ask_second_pass(text: str) -> str:
    """The configured provider, with a short pause after a failure so a down service costs nothing per upload."""
    if time.monotonic() < _down_until:
        raise RuntimeError("second pass paused after a failure")
    provider = _provider_name()
    if not provider:
        raise RuntimeError("no valid redaction provider configured")
    try:
        return _ask_bedrock(text) if provider == "bedrock" else _ask_local_model(text)
    except Exception:
        _mark_down()
        raise


def warm_second_pass() -> bool:
    """One tiny request to the LOCAL model so the first CV does not pay the load. Never calls Bedrock (paid)."""
    if not _second_pass_on() or _provider_name() != "ollama":
        return False
    import httpx

    from backend.app.config import get_settings

    s = get_settings()
    body = {"model": s.REDACT_LLM_MODEL, "stream": False, "keep_alive": KEEP_ALIVE,
            "options": {"num_predict": 1}, "messages": [{"role": "user", "content": "hi"}]}
    try:
        _chat(httpx, _ollama_url(s) + "/api/chat", body, max(float(s.REDACT_LLM_TIMEOUT_S), 60.0))
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("redact second pass warm-up failed: %s", type(exc).__name__)
        return False


def redaction_mode() -> str:
    """For /health: rules | rules+llm | rules (llm unavailable). Local: a 1 s model-list request. Bedrock: no
    paid probe, it is unavailable only while the pause after a failed call lasts. Never sends text."""
    if not _second_pass_on():
        return "rules"
    provider = _provider_name()
    if not provider:
        return "rules (llm unavailable)"
    if provider == "bedrock":
        return "rules (llm unavailable)" if time.monotonic() < _down_until else "rules+llm"
    import httpx

    from backend.app.config import get_settings

    s = get_settings()
    try:
        r = httpx.get(_ollama_url(s) + "/api/tags", timeout=1.0)
        r.raise_for_status()
        names = {m.get("name", "") for m in r.json().get("models", [])}
        want = s.REDACT_LLM_MODEL.split(":")[0]
        ok = any(n.split(":")[0] == want for n in names)
    except Exception:  # noqa: BLE001
        ok = False
    return "rules+llm" if ok else "rules (llm unavailable)"


# ---------------------------------------------------------------- candidate lines (X24, opt-in)
# Capitalised words that are not names on their own: months, days, function words and the verbs CV bullets
# start with. With NOT_A_NAME, STOP_TOKENS, ORG_WORDS, the skill taxonomy and the city list they decide which
# lines can still hold a name after the rules.
COMMON_WORDS = {
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
    "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "present",
    "current", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today",
    "the", "a", "an", "and", "or", "of", "for", "in", "on", "at", "to", "with", "by", "from", "as", "my", "our",
    "i", "we", "you", "your", "he", "she", "they", "it", "this", "that", "these", "dear", "hello", "hi", "re",
    "led", "built", "managed", "developed", "designed", "created", "improved", "reduced", "increased",
    "delivered", "supported", "worked", "implemented", "maintained", "coordinated", "trained", "wrote",
    "analyzed", "analysed", "prepared", "provided", "handled", "ran", "launched", "owned", "automated",
    "collaborated", "mentored", "migrated", "planned", "processed", "resolved", "responsible", "assisted",
    "conducted", "performed", "organized", "organised", "taught", "served", "cut", "drove", "used", "using",
    "achieved", "established", "monitored", "reported", "reviewed", "tested", "deployed", "completed",
    "bachelor", "master", "masters", "diploma", "degree", "certificate", "university", "college", "school",
    "canada", "canadian", "english", "french", "spanish", "fluent", "native", "intermediate", "basic",
    "available", "upon", "request", "page", "references", "remote", "hybrid", "onsite", "full", "part", "time",
}


@lru_cache(maxsize=1)
def _not_name_vocab() -> frozenset[str]:
    """Lowercase words a name never is here: our lists above, every skill alias of data/taxonomy/skills.csv,
    and the Canadian cities and provinces the app knows (ingest.normalize). Imported lazily: ai.redact is also
    used on its own by the bench."""
    from ingest.normalize import CITY_PROVINCE, PROVINCES
    from ml.taxonomy import _load

    words = set(NOT_A_NAME | STOP_TOKENS | ORG_WORDS | PARTICLES | COMMON_WORDS)
    words |= {w for h in HEADINGS for w in h.split()}
    for phrase in [*_load()[0], *CITY_PROVINCE, *PROVINCES.values()]:
        words.add(phrase)
        words |= set(phrase.split())  # "power bi" -> "power", "bi"; "nova scotia" -> both
    words |= {p.lower() for p in PROVINCES}
    return frozenset(words)


TAG_TEXT = re.compile(r"\[[A-Z_]+\]")


def maybe_name_word(word: str) -> bool:
    """True if word could be part of a person's name: letters only (accents, hyphens and apostrophes allowed),
    capitalised, at least 2 letters, and not a skill, a city, a job word, a month or a common word."""
    w = word.strip(".,;:()\"'“”*_|•-")
    if len(w) < 2 or not NAME_TOKEN.match(w) or not w[0].isupper():
        return False
    return w.lower() not in _not_name_vocab()


def candidate_lines(text: str) -> list[str]:
    """Lines of text (already redacted by the rules) that may still hold a person's name: those with at least
    one word that `maybe_name_word` accepts, our own [TAGS] ignored. In X24 these are the only lines the
    second pass sends with REDACT_LLM_SCOPE=lines."""
    return [line for line in text.split("\n")
            if any(maybe_name_word(w) for w in TAG_TEXT.sub(" ", line).split())]


def second_pass_names(text: str, ask=None, scope: str = "cv") -> tuple[str, int]:
    """Replace the names the local model finds in text (already redacted by the rules). A name counts only if
    it is in the text as a whole word, has a letter and isn't one of our own tags. scope "cv" sends the whole
    text; "lines" sends only `candidate_lines` (no call at all if there are none), and the names found are
    then replaced everywhere in the text. Any failure: (text, 0) and a warning with the error type only, never
    the text or the reply."""
    if scope == "lines":
        lines = candidate_lines(text)
        if not lines:
            return text, 0
        sent = "\n".join(lines)
    else:
        sent = text
    try:
        items = parse_pii_json((ask or _ask_second_pass)(sent))
    except Exception as exc:  # noqa: BLE001 - fail open on purpose: the rules already ran
        log.warning("redact second pass skipped: %s", type(exc).__name__)
        return text, 0
    if items is None:
        log.warning("redact second pass skipped: reply was not JSON")
        return text, 0
    names = {str(i.get("text", "")).strip() for i in items if str(i.get("type", "")).lower() == "name"}
    names = {n for n in names if len(n) >= 2 and any(c.isalpha() for c in n) and "[" not in n and "]" not in n}
    total = 0
    for name in sorted(names, key=len, reverse=True):
        text, n = whole_word_pattern(name).subn("[NAME]", text)
        total += n
    return text, total


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return (redacted_text, counts). Order matters: emails before links and handles, phones before ID numbers
    (a "+34 612 345 678" phone holds a SIN-shaped run), addresses before postal codes, and the name last
    (detected on the original text, so an email or link that contains it is already gone)."""
    tokens = detect_name(text)
    counts = dict.fromkeys(["email", "url", "phone", "address", "postal_code", "name", "dob", "id_number",
                            "handle"], 0)
    for label, pattern, keep_label, check in STEPS:
        text, n = _sub(pattern, label.upper(), text, keep_label, check)
        counts[label] += n
    text, n = _redact_contact_domains(text)
    counts["url"] += n
    text, n = _redact_name(text, tokens)
    counts["name"] += n
    text, n = _redact_people(text)
    counts["name"] += n
    if _second_pass_on():
        text, extra = second_pass_names(text, scope=_second_pass_scope())
        counts["name"] += extra
    return text, counts


def _second_pass_scope() -> str:
    """REDACT_LLM_SCOPE: cv (default, the whole text) or lines (only candidate lines, X24)."""
    from backend.app.config import get_settings

    scope = get_settings().REDACT_LLM_SCOPE.strip().lower()
    if scope not in {"cv", "lines"}:
        log.warning("REDACT_LLM_SCOPE=%r is not cv or lines: treated as cv", scope)
        return "cv"
    return scope


def _second_pass_on() -> bool:
    try:
        from backend.app.config import get_settings
    except ImportError:  # ai/ used on its own (the bench venv): the second pass needs the app settings
        return False
    mode = get_settings().REDACT_SECOND_PASS.strip().lower()
    if mode not in {"off", "llm"}:
        log.warning("REDACT_SECOND_PASS=%r is not off or llm: treated as off", mode)
    return mode == "llm"


# ---------------------------------------------------------------- segments: what was removed, where
_TAG_SPLIT = re.compile(r"(\[(?:EMAIL|URL|HANDLE|DOB|PHONE|ID_NUMBER|ADDRESS|POSTAL_CODE|NAME)\])")
_MAX_SPAN = 300  # no rule removes more than this in one piece (an address with its unit is ~80 characters)
_PHONE_CHARS = re.compile(r"[\d\s().+/\-–—]*(?:(?:x|ext\.?)\s*\d+)?", re.IGNORECASE)
_SPAN_OK = {
    "email": lambda x: "@" in x,
    "url": lambda x: not re.search(r"\s", x),
    "handle": lambda x: not re.search(r"\s", x),
    "phone": lambda x: _PHONE_CHARS.fullmatch(x.strip()) is not None and len(_digits(x)) >= 3,
    "name": lambda x: len(x) <= 80 and "@" not in x and not re.search(r"\d", x) and re.search(r"[^\W\d_]", x),
    "postal_code": lambda x: len(x) <= 12,
}


def redaction_segments(original: str, redacted: str, budget: int = 20_000) -> list[tuple[str, str | None]] | None:
    """Line the redacted text up with the original: [(text, None), (removed text, "email"), ...]. Joining the
    texts gives `original` back; putting each tag back gives `redacted`. It reads the real output of `redact`,
    it does not redact again: between two tags the redacted text is the original, word for word, so each tag
    covers exactly the original text between its neighbours. When that is ambiguous (a phone, a space, then an
    email) the candidate must look like what the tag stands for, and the longest one that does wins.

    None when the two texts can't be lined up (a CV that already contained "[NAME]"): callers then show the
    redacted text alone. Used by the upload's privacy animation; never logged."""
    parts = _TAG_SPLIT.split(redacted)  # literal, tag, literal, tag, ..., literal
    steps = [budget]

    def align(i: int, pos: int) -> list[tuple[str, str | None]] | None:
        steps[0] -= 1
        if steps[0] < 0:
            return None
        literal = parts[i]
        if not original.startswith(literal, pos):
            return None
        pos += len(literal)
        head = [(literal, None)] if literal else []
        if i == len(parts) - 1:
            return head if pos == len(original) else None
        tag = parts[i + 1][1:-1].lower()
        ok = _SPAN_OK.get(tag, lambda x: True)
        following = parts[i + 2]
        limit = min(len(original), pos + _MAX_SPAN)
        if i + 2 == len(parts) - 1:  # the last literal ends the text: the span is fixed
            ends = [len(original) - len(following)]
        else:
            ends, at = [], original.find(following, pos + 1) if following else pos + 1
            while 0 <= at <= limit:
                ends.append(at)
                at = original.find(following, at + 1) if following else at + 1
        for end in sorted((e for e in ends if pos < e <= limit and ok(original[pos:e])), reverse=True):
            rest = align(i + 2, end)
            if rest is not None:
                return [*head, (original[pos:end], tag), *rest]
        return None

    return align(0, 0)


# ---------------------------------------------------------------- CLI: check your own CV locally
def main(argv: list[str]) -> int:
    """python -m ai.redact <file.pdf|.docx|.txt>: print what the AI would see, plus the counts. Nothing leaves
    your machine: the file is read with the same parser the upload uses, and no model is called."""
    from pathlib import Path

    if len(argv) != 1 or not argv[0]:
        print("usage: python -m ai.redact <file.pdf|.docx|.txt>", file=sys.stderr)
        return 2
    path = Path(argv[0])
    ext = path.suffix.lower()
    if ext in {".pdf", ".docx"}:
        from backend.app.services.profile import extract_text

        raw, _pages = extract_text(path.read_bytes(), ext)
    else:
        raw = path.read_text(encoding="utf-8", errors="replace")
    out, counts = redact(raw)
    print(out)
    print("\n---- removed before any AI sees it ----")
    for label, n in counts.items():
        print(f"{label}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
