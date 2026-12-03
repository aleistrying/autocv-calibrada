"""Remove contact PII from CV text before it reaches any LLM (heuristic, Canada/US formats)."""

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")
STREET_SUFFIX = (r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Crescent|Cres|"
                 r"Court|Ct|Place|Pl|Terrace|Parkway|Pkwy|Circle|Trail|Square|Sq|Highway|Hwy)")
ADDRESS = re.compile(
    r"\b(?:(?:Unit|Apt|Suite)\s*\d+[A-Za-z]?,?\s*|\d+[A-Za-z]?-)?\d{1,6}\s+(?:[A-Z][A-Za-z'.-]*\s+){1,4}"
    + STREET_SUFFIX + r"\b\.?(?:\s+(?:East|West|North|South|E|W|N|S)\b)?"
)
POSTAL_CODE = re.compile(r"\b[A-CEGHJ-NPR-TVXY]\d[A-CEGHJ-NPR-TV-Z]\s?\d[A-CEGHJ-NPR-TV-Z]\d\b")
URL = re.compile(r"https?://\S+|\b(?:www\.)?linkedin\.com/\S+", re.IGNORECASE)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return (redacted_text, counts). Order matters: emails before phones, addresses before postal codes."""
    counts: dict[str, int] = {}
    for label, pattern in (("email", EMAIL), ("url", URL), ("phone", PHONE), ("address", ADDRESS),
                           ("postal_code", POSTAL_CODE)):
        text, n = pattern.subn(f"[{label.upper()}]", text)
        counts[label] = n
    return text, counts
