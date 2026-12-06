"""Normalize raw postings: HTML to text, city/province, work mode, CAD salary (hour/year, no FX), content hash."""

from __future__ import annotations

import hashlib
import html
import re
from html.parser import HTMLParser

from ingest.contracts import NormalizedPosting, RawPosting, Requirements

PROVINCES = {"ON": "ontario", "QC": "quebec", "BC": "british columbia", "AB": "alberta", "MB": "manitoba",
             "SK": "saskatchewan", "NS": "nova scotia", "NB": "new brunswick", "NL": "newfoundland",
             "PE": "prince edward island", "YT": "yukon", "NT": "northwest territories", "NU": "nunavut"}
CITY_PROVINCE = {"toronto": "ON", "ottawa": "ON", "mississauga": "ON", "hamilton": "ON", "kitchener": "ON",
                 "waterloo": "ON", "london": "ON", "windsor": "ON", "kingston": "ON", "markham": "ON",
                 "brampton": "ON", "vaughan": "ON", "oakville": "ON", "sudbury": "ON", "guelph": "ON",
                 "montreal": "QC", "montréal": "QC", "quebec city": "QC", "gatineau": "QC", "laval": "QC",
                 "vancouver": "BC", "burnaby": "BC", "victoria": "BC", "surrey": "BC", "richmond": "BC",
                 "calgary": "AB", "edmonton": "AB", "winnipeg": "MB", "regina": "SK", "saskatoon": "SK",
                 "halifax": "NS", "fredericton": "NB", "moncton": "NB", "st. john's": "NL", "charlottetown": "PE"}
# City names that also exist outside Canada (London UK, Richmond VA...): they count only next to a
# province or "Canada".
AMBIGUOUS_CITIES = {"london", "windsor", "richmond", "victoria", "kingston", "hamilton", "surrey", "waterloo"}
# Places that mark a location as outside Canada when nothing Canadian is named next to them.
FOREIGN = re.compile(r"\b(us|usa|united states|u\.s\.|uk|united kingdom|england|ireland|dublin|poland|spain|"
                     r"portugal|germany|berlin|france|paris|netherlands|amsterdam|india|bangalore|bengaluru|"
                     r"brazil|mexico|australia|sydney|singapore|japan|tokyo|emea|apac|latam|europe)\b")
BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.parts.append("\n- ")
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(raw_html: str | None) -> str:
    """Strip tags (Greenhouse double-escapes its HTML, so unescape first), keep line breaks for blocks."""
    if not raw_html:
        return ""
    parser = _TextExtractor()
    parser.feed(html.unescape(raw_html))
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out = "\n".join(ln for ln in lines if ln)
    return re.sub(r"\n- \n", "\n- ", out)


def parse_location(location_text: str | None) -> tuple[str | None, str | None, str | None]:
    """(city, province code, country) from "Toronto, ON", "Remote - Canada", "Vancouver, British Columbia"..."""
    if not location_text:
        return None, None, None
    low = location_text.lower()
    province = next((code for code, name in PROVINCES.items()
                     if re.search(rf"\b{code}\b", location_text) or name in low), None)
    city = next((c for c in CITY_PROVINCE if re.search(rf"\b{re.escape(c)}\b", low)), None)
    if city in AMBIGUOUS_CITIES and not province and "canada" not in low:
        city = None  # "London" alone is far more often London, UK
    city = {"montréal": "montreal"}.get(city, city) if city else None
    if city and not province:
        province = CITY_PROVINCE[city]
    country = "CA" if (province or city or "canada" in low) else None
    named_in_full = "canada" in low or any(name in low for name in PROVINCES.values())
    unambiguous_city = city is not None and city not in AMBIGUOUS_CITIES
    if FOREIGN.search(low) and not (named_in_full or unambiguous_city):
        country = "OTHER"  # "Remote US", "Amsterdam, NL" (NL is not Newfoundland here), "Dublin/London"
    return (city.title() if city else None), province, country


def is_canadian(location_text: str | None, description: str = "") -> bool:
    """True for a Canadian location, or a bare "Remote" whose description mentions Canada.

    A location that names another country ("Remote Poland", "London") is never Canadian, even if the
    description mentions Canada somewhere (global companies often do).
    """
    _, _, country = parse_location(location_text)
    if country == "CA":
        return True
    if country == "OTHER":
        return False
    if location_text and "remote" in location_text.lower():
        return "canada" in description.lower()[:3000]
    return False


def parse_work_mode(*texts: str | None) -> str:
    joined = " ".join(t for t in texts if t).lower()
    if re.search(r"\bhybrid\b", joined):
        return "hybrid"
    if re.search(r"\bremote\b|work from home|wfh", joined):
        return "remote"
    if re.search(r"\bon[- ]?site\b|in[- ]office|in person", joined):
        return "onsite"
    return "unknown"


_MONEY = r"\$?\s?(\d{1,3}(?:[,\s]\d{3})+|\d+(?:\.\d+)?)\s*([kK])?"


def parse_salary(text: str) -> tuple[float | None, float | None, str | None, str]:
    """(min, max, currency, unit) from text such as "$65,000 - $78,000 per year", "$32.50/hour", "$90K–$110K".

    Currency: CAD unless USD is stated (no FX conversion). Unit: hour if an hourly marker is present or the
    amounts are under 500, year if a yearly marker is present or amounts are >= 10,000.
    """
    m = re.search(_MONEY + r"\s*(?:-|–|—|to)\s*" + _MONEY, text)
    if m:
        lo, hi = _amount(m.group(1), m.group(2)), _amount(m.group(3), m.group(4))
    else:
        m = re.search(r"(?:\$|CAD\s?)" + _MONEY[3:], text)
        if not m:
            return None, None, None, "unknown"
        lo = hi = _amount(m.group(1), m.group(2))
    window = text[max(0, m.start() - 40): m.end() + 40].lower()
    currency = "USD" if re.search(r"\busd\b|us\$", window) else "CAD"
    if re.search(r"/\s?h(ou)?r|per hour|an hour|hourly|/hr", window) or hi < 500:
        unit = "hour"
    elif re.search(r"per year|annual|/\s?y(ea)?r|a year|salary", window) or lo >= 10_000:
        unit = "year"
    else:
        unit = "unknown"
    if lo > hi:
        lo, hi = hi, lo
    return lo, hi, currency, unit


def _amount(number: str, k: str | None) -> float:
    value = float(re.sub(r"[,\s]", "", number))
    return value * 1000 if k else value


def content_hash(title: str, company: str, description: str) -> str:
    """Stable hash of the visible content (case and whitespace insensitive); used for dedupe and caching."""
    norm = " ".join(f"{title}|{company}|{description}".lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def normalize(raw: RawPosting) -> NormalizedPosting:
    description = raw.raw.get("description") or html_to_text(raw.description_html)
    city, province, country = parse_location(raw.location_text)
    work_mode = raw.raw.get("work_mode") or parse_work_mode(raw.location_text, raw.title, description[:2000])
    if "salary_min" in raw.raw:
        smin, smax = raw.raw.get("salary_min"), raw.raw.get("salary_max")
        currency, unit = raw.raw.get("salary_currency"), raw.raw.get("salary_unit", "unknown")
    else:
        smin, smax, currency, unit = parse_salary(description)
    if work_mode == "remote" and country is None:
        country = "CA" if is_canadian(raw.location_text, description) else None
    reqs = raw.raw.get("requirements")
    return NormalizedPosting(
        source=raw.source, source_id=raw.source_id, url=raw.url, title=raw.title.strip(),
        company=raw.company.strip(), location_text=raw.location_text, city=raw.raw.get("city", city),
        province=raw.raw.get("province", province), country=raw.raw.get("country", country), work_mode=work_mode,
        salary_min=smin, salary_max=smax, salary_currency=currency, salary_unit=unit, description=description,
        published_at=raw.published_at, deadline=raw.raw.get("deadline"),
        status="gone" if raw.raw.get("status") == "gone" else "active",
        content_hash=content_hash(raw.title, raw.company, description),
        requirements=Requirements(**reqs) if reqs else None)
