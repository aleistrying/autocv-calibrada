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


# Explicit work-arrangement phrases that are safe to look for anywhere in a long description (a bare
# "remote" is not: "work with remote teams"). French: hybride, télétravail, en présentiel.
_MODE_TAGS = [("hybrid", r"#li-hybrid|\bhybrid (schedule|work|role|model|position)|\bhybride\b"),
              ("remote", r"#li-remote|fully remote|100% remote|remote-first|télétravail complet|"
                         r"entièrement à distance"),
              ("onsite", r"#li-onsite|#li-office|\bfully on-?site|\ben présentiel\b")]


def parse_work_mode(*texts: str | None, full_description: str = "") -> str:
    """Work mode from the location, title and description start; if that says nothing, look for explicit
    phrases ("hybrid schedule", "#LI-Remote", "calendrier hybride") anywhere in the full description."""
    joined = " ".join(t for t in texts if t).lower()
    if re.search(r"\bhybrid(e)?\b", joined):
        return "hybrid"
    if re.search(r"\bremote\b|work from home|wfh|télétravail", joined):
        return "remote"
    if re.search(r"\bon[- ]?site\b|in[- ]office|in person|en présentiel", joined):
        return "onsite"
    low = full_description.lower()
    for mode, pattern in _MODE_TAGS:
        if re.search(pattern, low):
            return mode
    return "unknown"


# One money amount: optional currency marks before it ("CAD $", "CA$", "US$"), the number (thousands with
# commas or spaces, optional cents, optional K), and an optional "$" or "CAD" after it ("72 000 $").
_MONEY = re.compile(r"(?P<pre>(?:(?:CAD|CA\$|C\$|US\$|USD|\$)\s?){0,2})"
                    r"(?P<num>\d{1,3}(?:[,\u00a0\u202f ]\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
                    r"(?P<k>\s?[kK]\b)?(?P<post>\s?\$|\s(?:CAD|USD)\b)?(?P<tail>[+MmBb%])?")
_RANGE_JOIN = re.compile(r"\s*(?:-|–|—|to|à|and)\s*$")
_HOURLY = re.compile(r"/\s?h(ou)?r|per hour|an hour|hourly|/\s?heure|de l'heure|par heure|l'heure")
_MONTHLY = re.compile(r"monthly|per month|a month|/\s?mo(nth)?\b|par mois|mensuel")
_YEARLY = re.compile(r"per year|annual|/\s?y(ea)?r|a year|salary|par an|annuel")
_SALARY_WORDS = re.compile(r"salary|pay|range|compensation|ote|wage|salaire|rémunération|échelle|fourchette")


def _money_tokens(text: str) -> list[tuple[int, int, float, bool]]:
    """Every amount in the text as (start, end, value, has_currency_mark).

    Skips "$100M", "$5 million", "$200K+" and "20%"."""
    out = []
    for m in _MONEY.finditer(text):
        if m.group("tail") or re.match(r"\s*(million|billion|mn|bn)\b", text[m.end():m.end() + 12], re.I):
            continue
        value = float(re.sub(r"[,\s\u00a0\u202f]", "", m.group("num")))
        if m.group("k"):
            value *= 1000
        has_mark = bool(m.group("pre").strip() or m.group("post"))
        out.append((m.start(), m.end(), value, has_mark))
    return out


def _candidates(text: str) -> list[tuple[int, int, float, float]]:
    """Salary candidates (start, end, lo, hi): two amounts joined by "-", "to", "à"... or a single amount.
    At least one side must carry a currency mark, so "5-7 years" or "8-10 deals" never count."""
    tokens = _money_tokens(text)
    out, used = [], set()
    for i in range(len(tokens) - 1):
        a, b = tokens[i], tokens[i + 1]
        if (a[3] or b[3]) and _RANGE_JOIN.match(text[a[1]:b[0]]) and b[0] - a[1] <= 8:
            out.append((a[0], b[1], a[2], b[2]))
            used.update((i, i + 1))
    out += [(t[0], t[1], t[2], t[2]) for i, t in enumerate(tokens) if i not in used and t[3]]
    return out


def parse_salary(text: str) -> tuple[float | None, float | None, str | None, str]:
    """(min, max, currency, unit) from text such as "$65,000 - $78,000 per year", "$32.50/hour", "$90K–$110K",
    "CAD $102,000 - CAD $127,500", "34 $ à 36 $/heure CAD".

    Only amounts with a currency mark count. When a posting lists several ranges (US and Canada), the one
    next to "CAD" or "Canada" wins. Currency: CAD unless USD is stated (no FX conversion). Unit: hour or
    year from the words around the amount, else by size (< 500 = hour, >= 10,000 = year). Monthly pay is
    converted to yearly (x 12) because the contract has only hour/year.
    """
    best, best_score = None, None
    for start, end, lo, hi in _candidates(text):
        before, around = text[max(0, start - 100):start].lower(), text[max(0, start - 40):end + 40].lower()
        if _MONTHLY.search(around):
            unit, factor = "month", 12
        elif _HOURLY.search(around) or hi < 500:
            unit, factor = "hour", 1
        elif _YEARLY.search(around) or lo >= 10_000:
            unit, factor = "year", 1
        else:
            unit, factor = "unknown", 1
        plausible = {"hour": 10 <= lo <= 500, "month": 1_000 <= lo <= 50_000, "year": 15_000 <= lo <= 1_000_000,
                     "unknown": False}[unit]
        if not plausible or hi > lo * 4:
            continue
        currency = "USD" if re.search(r"\busd\b|us\$", around) else "CAD"
        score = (2 if re.search(r"\bcad\b|ca\$|canad", before + around) else 0) \
            + (1 if _SALARY_WORDS.search(before) else 0) + (1 if lo != hi else 0) - (2 if currency == "USD" else 0)
        if best_score is None or score > best_score:
            best, best_score = (lo * factor, hi * factor, currency, "year" if unit == "month" else unit), score
    if best is None:
        return None, None, None, "unknown"
    lo, hi, currency, unit = best
    return min(lo, hi), max(lo, hi), currency, unit


def content_hash(title: str, company: str, description: str) -> str:
    """Stable hash of the visible content (case and whitespace insensitive); used for dedupe and caching."""
    norm = " ".join(f"{title}|{company}|{description}".lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def normalize(raw: RawPosting) -> NormalizedPosting:
    """RawPosting -> NormalizedPosting. Values an adapter put in `raw.raw` (work_mode, salary_*, city, ...) win over
    what is parsed from the text; a remote posting with no country is marked CA only when it reads as Canadian."""
    description = raw.raw.get("description") or html_to_text(raw.description_html)
    city, province, country = parse_location(raw.location_text)
    work_mode = raw.raw.get("work_mode") or parse_work_mode(raw.location_text, raw.title, description[:2000],
                                                                 full_description=description)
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
