"""Remove personal data from CV text before it reaches any LLM. Plain regexes plus one name heuristic.

Removed (each replaced by a tag such as [NAME] and counted):
  name         the person's name, found in the header block (see `detect_name`) or in "First/Last Name:" fields
  email        any email address, also one the PDF parser split with a space or line break
  url          links with or without http(s)://: LinkedIn, GitHub, GitLab, Behance, portfolio sites (.dev, .me ...)
  handle       social handles: "@someone", "GitHub: someone", "Twitter: someone"
  dob          date of birth ("DOB: 1990-03-12", "Born March 12, 1990") and "Age: 34"
  phone        North American and international numbers (+44 ..., 0044 ...), any number after "Phone:"/"Mob:",
               and any run of 10 to 13 digits
  id_number    SIN/SSN-like numbers, passport, licence, certificate and health card numbers
  address      street addresses (also numbered streets: "130th St NE"), apartment/unit numbers, PO boxes
  postal_code  Canadian postal codes, US ZIP codes, and any code after "Postcode:"/"ZIP:"/"PIN:"
Kept on purpose, because matching needs them: city and province, job titles, companies, skills, dates of work,
credentials such as "RN" or "P.Eng.".

This is a heuristic, not a guarantee. Check a CV on your own laptop with `python -m ai.redact <file>`.
"""

from __future__ import annotations

import re
import sys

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
WEB_LABEL = re.compile(r"\b((?:Portfolio|Website|Personal site|Homepage|Blog|Web)\s*:\s*)(?!\[)(\S+)", re.IGNORECASE)

HANDLE_LABEL = re.compile(r"\b((?:GitHub|GitLab|Twitter|Instagram|Facebook|Telegram|Discord|Skype|Mastodon|Bluesky|"
                          r"TikTok|Threads|Behance|Dribbble|Medium|Kaggle|LinkedIn)\s*:\s*)(?!\[)@?[\w.-]+",
                          re.IGNORECASE)
AT_HANDLE = re.compile(r"(?<![\w@.])@[A-Za-z0-9_][A-Za-z0-9_.]{1,29}\b")

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE = (r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"                                  # 12/03/1990, 03.12.1990
         r"|\d{4}[/.-]\d{1,2}[/.-]\d{1,2}"                                     # 1990-03-12
         r"|(?:\d{1,2}(?:st|nd|rd|th)?\s+)?" + _MONTH + r"(?:\s+\d{1,2}(?:st|nd|rd|th)?)?,?\s+\d{4})")  # 12 March 1990
DOB = re.compile(r"\b(?:Date\s+of\s+birth|Birth\s*date|Birthday|D\.?O\.?B\.?|Born(?:\s+on)?)"
                 r"(?:\s+(?:is|was))?\s*[:-]?\s*" + _DATE
                 + r"|\bAge\s*:\s*\d{1,3}\b", re.IGNORECASE)

PHONE_INTL = re.compile(r"(?:\(\+\d{1,3}\)|\+\d{1,3}|\b00\d{1,3})(?:[ .-]*\(?\d{1,5}\)?){2,6}")
PHONE = re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")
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
ADDRESS = re.compile(
    r"\b(?:(?:Unit|Apt|Suite)\s*\d+[A-Za-z]?,?\s*|\d+[A-Za-z]?-)?\d{1,6}\s+"
    r"(?:(?:[A-Z][A-Za-z'.-]*|\d{1,4}(?:st|nd|rd|th)?)\s+){1,4}"   # "Maple", "4th", "130th", "6"
    + STREET_SUFFIX + r"\b\.?(?:\s+(?:East|West|North|South|NE|NW|SE|SW|E|W|N|S)\b)?"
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
PARTICLES = {"de", "da", "del", "della", "der", "di", "do", "dos", "du", "la", "le", "van", "von", "bin", "al"}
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
    patterns += [esc[-1] + r",\s*" + esc[0],                                             # Okafor, Grace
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


STEPS = [  # (count key, pattern, keep the label?, extra check)
    ("email", EMAIL, False, None),
    ("email", EMAIL_BROKEN, False, None),
    ("url", URL, False, None),
    ("url", PORTFOLIO, False, None),
    ("url", WEB_LABEL, True, None),
    ("handle", HANDLE_LABEL, True, None),
    ("handle", AT_HANDLE, False, None),
    ("dob", DOB, False, None),
    ("phone", PHONE_INTL, False, lambda m: 8 <= len(_digits(m.group(0))) <= 15),
    ("phone", PHONE, False, None),
    ("phone", PHONE_RUN, False, None),
    ("phone", PHONE_LABEL, True, lambda m: len(_digits(m.group(2))) >= 7),
    ("id_number", ID_LABEL, False, None),
    ("id_number", LICENCE_NUMBER, True, None),
    ("id_number", SSN, False, None),
    ("id_number", SIN, False, lambda m: _luhn_ok(_digits(m.group(0)))),
    ("address", ADDRESS, False, None),
    ("address", UNIT, False, None),
    ("address", PO_BOX, False, None),
    ("postal_code", POSTAL_LABEL, True, None),
    ("postal_code", POSTAL_CODE, False, None),
    ("name", NAME_PART, True, None),
]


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
    text, n = _redact_name(text, tokens)
    counts["name"] += n
    return text, counts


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
