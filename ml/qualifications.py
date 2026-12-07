"""Normalize academic qualifications and professional licences."""

import re

EDU_RANK = {
    "none": 0,
    "diploma": 1,
    "bachelor": 2,
    "master": 3,
    "phd": 4,
}

#Create te dictionary of academic qualifications and their aliases
EDUCATION_ALIASES = {
    "none": (
        "none",
        "no degree",
        # High school is below every level a posting asks for (diploma = college diploma), so it ranks 0.
        "high school",
        "high school diploma",
        "secondary school",
        "secondary school diploma",
        "ontario secondary school diploma",
        "ossd",
        "ged",
    ),
    "diploma": (
        "diploma",
        "college diploma",
        "advanced diploma",
        "ontario college diploma",
        "ontario college advanced diploma",
    ),
    "bachelor": (
        "bachelor",
        "bachelors",
        "bachelor's",
        "bachelor's degree",
        "bachelor degree",
        "bachelor of science",
        "bachelor of engineering",
        "bachelor of arts",
        "bachelor of commerce",
        "bachelor of business administration",
        "bachelor of applied science",
        "bachelor of computer science",
        "bsc",
        "beng",
        "ba",
        "bcom",
        "bba",
        "basc",
        "bcs",
        "bs",
    ),
    "master": (
        "master",
        "masters",
        "master's",
        "master's degree",
        "master degree",
        "master of science",
        "master of engineering",
        "master of arts",
        "master of business administration",
        "master of applied science",
        "msc",
        "meng",
        "ma",
        "mba",
        "masc",
        "ms",
    ),
    "phd": (
        "phd",
        "doctorate",
        "doctoral degree",
        "doctor of philosophy",
    ),
}

def _normalize_qualification(value: str) -> str:
    """Normalize punctuation, whitespace and letter case."""
    value = value.lower().strip()
    value = value.replace(".", "")
    value = value.replace("’", "'")

    return re.sub(r"\s+", " ", value)

# Build the search dictionary
_EDUCATION_LOOKUP = {
    _normalize_qualification(alias): canonical
    for canonical, aliases in EDUCATION_ALIASES.items()
    for alias in aliases
}

# "<level> in/of <field>" ("Diploma in IT", "Bachelor's in Nursing", "Master of Data Science"): the level is the
# first word. A value naming a second level ("Bachelor's and Master's") is left to the caller (ml/gates.py reads
# every level of a free-text line). High school is checked first so "High school diploma" is not a college diploma.
_HIGH_SCHOOL = re.compile(r"\b(high school|secondary school|ossd|ged)\b")
_LEVEL_PREFIX = [
    ("diploma", re.compile(r"^((ontario )?college |advanced )?diploma (in|of) ")),
    ("bachelor", re.compile(r"^(bachelor'?s?|bsc|beng|basc|bcom|bba|ba|bs)( degree)? (in|of) ")),
    ("master", re.compile(r"^(master'?s?|msc|meng|masc|mba|ma|ms)( degree)? (in|of) ")),
    ("phd", re.compile(r"^(phd|doctorate) (in|of) ")),
]
_OTHER_LEVEL = re.compile(r"\b(diploma|bachelor|master|phd|doctor|doctorate|certificate)")


def normalize_education(value: str | None) -> str | None:
    """Return a recognized academic level or None: an alias of EDUCATION_ALIASES, high school (none), or a value
    that starts with a level ("Diploma in IT" -> diploma)."""
    if not value:
        return None

    key = _normalize_qualification(value)

    if key in _EDUCATION_LOOKUP:
        return _EDUCATION_LOOKUP[key]
    if _HIGH_SCHOOL.search(key):
        return "none"
    for level, pattern in _LEVEL_PREFIX:
        m = pattern.match(key)
        if m and not _OTHER_LEVEL.search(key[m.end():]):
            return level
    return None

def education_rank(value: str | None) -> int | None:
    """Return the rank of a recognized academic level."""
    canonical = normalize_education(value)

    if canonical is None:
        return None

    return EDU_RANK[canonical]

# Define the dictionary of professional licences and their aliases
LICENCE_ALIASES = {
    "peng": (
        "p.eng.",
        "peng",
        "professional engineer",
        "professional engineer licence",
        "professional engineer license",
    ),
    "eit": (
        "eit",
        "engineer-in-training",
        "engineer in training",
        "engineering intern",
    ),
    "cpa": (
        "cpa",
        "chartered professional accountant",
    ),
    "rn": (
        "rn",
        "registered nurse",
    ),
    "rpn": (
        "rpn",
        "registered practical nurse",
    ),
    "cno_rn": (
        "cno rn",
        "cno registered nurse",
        "college of nurses of ontario registered nurse",
        "cno registration (rn)",
    ),
    "cno_rpn": (
        "cno rpn",
        "cno registered practical nurse",
        "college of nurses of ontario registered practical nurse",
        "cno registration (rpn)",
    ),
    "oaa": (
        "oaa architect",
        "oaa architect licence",
        "ontario association of architects licence",
    ),
    "oaa_intern": (
        "oaa intern",
        "oaa intern architect",
        "intern architect oaa",
        "oaa intern registration",
    ),
    "lso_lawyer": (
        "lso lawyer",
        "lso lawyer licence",
        "law society of ontario lawyer licence",
    ),
    "lso_paralegal": (
        "lso paralegal",
        "lso paralegal licence",
        "law society of ontario paralegal licence",
    ),
    "llqp": (
        "llqp",
        "life licence qualification program",
        "life license qualification program",
    ),
    "ontario_general_insurance_adjuster": (
        "ontario general insurance adjuster licence",
        "ontario general insurance adjuster license",
    ),
    "309a": (
        "309a",
        "309a licence",
        "309a certificate of qualification",
        "construction and maintenance electrician 309a",
    ),
    "442a": (
        "442a",
        "442a licence",
        "442a certificate of qualification",
        "industrial electrician 442a",
    ),
    "313a": (
        "313a",
        "313a licence",
        "313a certificate of qualification",
        "refrigeration and air conditioning systems mechanic 313a",
        "313a certificate",
    ),
    "g2": (
        "g2",
        "gas technician 2",
        "gas technician g2",
        "g2 gas technician",
        "g2 gas licence",
    ),
}

_LICENCE_LOOKUP = {
    _normalize_qualification(alias): canonical
    for canonical, aliases in LICENCE_ALIASES.items()
    for alias in (canonical, *aliases)
}


def _compact(value: str) -> str:
    """Letters and digits only: "P. Eng", "P.Eng." and "PEng" are all "peng"."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


_LICENCE_COMPACT = {_compact(alias): canonical for alias, canonical in _LICENCE_LOOKUP.items()}
# A held licence with one of these words is not a licence held now ("CPA candidate", "former RN").
NOT_HELD = re.compile(r"\b(candidate|former|formerly|expired|lapsed|pending|student|not|no longer|applicant|"
                      r"applying|in progress|working towards?|eligible|eligibility)\b", re.I)


def normalize_licence(value: str | None) -> str | None:
    """Return a recognized professional qualification or None. Punctuation and spacing don't matter."""
    if not value:
        return None

    key = _normalize_qualification(value)

    return _LICENCE_LOOKUP.get(key) or _LICENCE_COMPACT.get(_compact(value))


def _licence_parts(value: str) -> list[str]:
    """The whole value and its pieces: "Registered Nurse (RN), CNO" -> the whole, "Registered Nurse", "RN", "CNO"."""
    return [value, *(p for p in re.split(r"[(),;/|]", value) if p.strip())]


# Driver's licences are written many ways ("Valid G2 driver's licence with a clean abstract", "Minimum Class 5
# License", "driver’s license (valid in Ontario)"). Any ordinary one answers any other: the class is not checked
# (a G2 and a full G, or Ontario's G and a Class 5 elsewhere, are treated as the same answer). Commercial classes
# (Class 1-4, AZ, DZ) are a different licence and are matched only word for word.
_DRIVER = re.compile(r"driv(?:er|ing)\s*['’]?\s*s?\s*['’]?\s*licen[cs]e"
                     r"|\bclass\s*[5-7]\s*licen[cs]e|\bG[12]?\s+licen[cs]e", re.I)
_COMMERCIAL = re.compile(r"\bclass\s*[1-4]\b|\b[adz]z\b", re.I)
_DRIVER_CLASS = re.compile(r"\b(G2|G1|G|class\s*[5-7])\b", re.I)


def is_drivers_licence(value: str | None) -> bool:
    """True for an ordinary (non-commercial) driver's licence, however the posting or the user words it."""
    return bool(value and _DRIVER.search(value) and not _COMMERCIAL.search(value))


def licence_label(value: str) -> str:
    """The short name to ask about and to save: "G2 driver's licence" for any wording of a driver's licence
    (its class when one is named), else the requirement as written."""
    if not is_drivers_licence(value):
        return value.strip()
    cls = _DRIVER_CLASS.search(value)
    if not cls:
        return "driver's licence"
    name = cls.group(1)
    name = name.upper() if len(name) <= 2 else "Class " + name.split()[-1][-1]
    return f"{name} driver's licence"


def licences_match(required: str, held: str) -> bool:
    """Check whether a held qualification satisfies a required one.

    Matches when, ignoring punctuation, spacing and case, the two are the same, or a piece of the held value
    (split at parentheses, commas, slashes) is a known alias of the same licence, or the required value is a
    single-word abbreviation ("RN", "P.Eng.") written as a whole word inside the held one ("Registered Nurse (RN)").
    A held value that says it is not held now (NOT_HELD: candidate, former, expired...) never matches."""
    required_key = _compact(required or "")
    held_key = _compact(held or "")

    if not required_key or not held_key:
        return False

    if required_key == held_key:
        return True

    if NOT_HELD.search(held) and not NOT_HELD.search(required):
        return False

    # A driver's licence answers any other wording of one and nothing else (a held "G2 driver's licence" must not
    # meet the gas technician "G2" through the single-word rule below).
    if is_drivers_licence(required) or is_drivers_licence(held):
        return is_drivers_licence(required) and is_drivers_licence(held)

    required_canonical = normalize_licence(required)
    if required_canonical is not None and any(normalize_licence(p) == required_canonical
                                              for p in _licence_parts(held)):
        return True

    words = _normalize_qualification(required).split()
    held_words = {_compact(w) for w in re.split(r"[\s(),;/|]+", held)}
    return len(words) == 1 and required_key in held_words


# Language names in the language itself, so a CV that says "Français" meets a posting that asks for French.
# Keys are lower case without accents (see normalize_language).
LANGUAGE_ENDONYMS = {
    "francais": "french", "anglais": "english", "espanol": "spanish", "castellano": "spanish",
    "deutsch": "german", "italiano": "italian", "portugues": "portuguese", "nederlands": "dutch",
    "polski": "polish", "russkii": "russian", "русский": "russian", "українська": "ukrainian",
    "tieng viet": "vietnamese", "tagalog": "filipino", "farsi": "persian", "فارسی": "persian",
    "العربية": "arabic", "हिन्दी": "hindi", "ਪੰਜਾਬੀ": "punjabi", "اردو": "urdu", "ગુજરાતી": "gujarati",
    "தமிழ்": "tamil", "বাংলা": "bengali", "中文": "chinese", "普通话": "mandarin", "廣東話": "cantonese",
    "粵語": "cantonese", "日本語": "japanese", "한국어": "korean",
}


def normalize_language(value: str) -> str:
    """Lower case, accents removed, endonyms in English: "Français" -> "french", "Español" -> "spanish"."""
    import unicodedata

    key = re.sub(r"\s+", " ", value.strip().lower())
    plain = "".join(c for c in unicodedata.normalize("NFKD", key) if not unicodedata.combining(c))
    return LANGUAGE_ENDONYMS.get(plain) or LANGUAGE_ENDONYMS.get(key) or plain
