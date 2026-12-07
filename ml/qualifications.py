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

def normalize_education(value: str | None) -> str | None:
    """Return a recognized academic level or None."""
    if not value:
        return None

    key = _normalize_qualification(value)

    return _EDUCATION_LOOKUP.get(key)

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

def normalize_licence(value: str | None) -> str | None:
    """Return a recognized professional qualification or None."""
    if not value:
        return None

    key = _normalize_qualification(value)

    return _LICENCE_LOOKUP.get(key)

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
    """Check whether two professional qualifications match."""
    required_key = _normalize_qualification(required)
    held_key = _normalize_qualification(held)

    if not required_key or not held_key:
        return False

    if required_key == held_key:
        return True

    if is_drivers_licence(required) and is_drivers_licence(held):
        return True

    required_canonical = normalize_licence(required)
    held_canonical = normalize_licence(held)

    return (
        required_canonical is not None
        and held_canonical is not None
        and required_canonical == held_canonical
    )