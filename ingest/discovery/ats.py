"""Applicant-tracking systems: guess a company's board slug, probe the four public ATS APIs, and spot ATS links
embedded in a careers page.

Four ATS have a public, documented, key-free posting API that our ingest adapters already read: Greenhouse,
Lever, Ashby and SmartRecruiters. For those, `probe` asks the API whether a slug has open postings and
`adapter` builds the normal adapter (its requests go through `net.Web`). Every other ATS, and the public-sector
job sites, is only DETECTED from links in a careers page (`detect`); its postings are read from schema.org
JobPosting JSON-LD when the page has it (`pages.py`), never by scraping a site's own search.
"""

from __future__ import annotations

import re
import unicodedata

from ingest.discovery.net import FetchError, Web
from ingest.sources.ashby import AshbySource
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource
from ingest.sources.smartrecruiters import SmartRecruitersSource

READABLE = ("greenhouse", "lever", "ashby", "smartrecruiters")
PROBE_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings",
}
PROBE_PARAMS = {"greenhouse": {"content": "false"}, "lever": {"mode": "json", "limit": "1"},
                "ashby": None, "smartrecruiters": {"limit": "1"}}

# (kind, pattern); group 1, when present, is the company's slug on that system. Order matters only for display.
PATTERNS: list[tuple[str, str]] = [
    ("greenhouse", r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)"),
    ("greenhouse", r"boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)"),
    ("lever", r"jobs\.lever\.co/([A-Za-z0-9_.-]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)"),
    ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"),
    ("workday", r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com"),
    ("workable", r"apply\.workable\.com/([a-z0-9-]+)"),
    ("bamboohr", r"([a-z0-9-]+)\.bamboohr\.com"),
    ("icims", r"([a-z0-9-]+)\.icims\.com"),
    ("taleo", r"([a-z0-9-]+)\.taleo\.net"),
    ("ultipro", r"recruiting\d*\.ultipro\.(?:com|ca)/([A-Za-z0-9]+)"),
    ("ukg", r"([a-z0-9-]+)\.rec\.pro\.ukg\.net"),
    ("jobvite", r"jobs\.jobvite\.com/([a-z0-9-]+)"),
    ("recruitee", r"([a-z0-9-]+)\.recruitee\.com"),
    ("teamtailor", r"([a-z0-9-]+)\.teamtailor\.com"),
    ("personio", r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)"),
    ("successfactors", r"(career\d*\.successfactors\.(?:com|eu)|jobs\.sap\.com|rmkcdn\.successfactors\.com)"),
    ("adp", r"(workforcenow\.adp\.com)"),
    ("dayforce", r"jobs\.dayforcehcm\.com/(?:[a-z]{2}-[A-Z]{2}/)?([a-z0-9-]+)"),
    ("jazzhr", r"([a-z0-9-]+)\.applytojob\.com"),
    ("breezy", r"([a-z0-9-]+)\.breezy\.hr"),
    ("rippling", r"ats\.rippling\.com/([a-z0-9-]+)"),
    ("paylocity", r"recruiting\.paylocity\.com/recruiting/jobs/All/([A-Za-z0-9-]+)"),
    ("njoyn", r"([a-z0-9-]+\.)?njoyn\.com"),  # many Ontario municipalities, hospitals and agencies
    ("hiringthing", r"([a-z0-9-]+)\.hiringthing\.com"),
    ("pinpoint", r"([a-z0-9-]+)\.pinpointhq\.com"),
    # public-sector and education job sites
    ("gc_jobs", r"(emploisfp-psjobs\.cfp-psc\.gc\.ca|jobs-emplois\.gc\.ca|canada\.ca/en/services/jobs/opportunities)"),
    ("ontario_ops", r"(gojobs\.gov\.on\.ca)"),
    ("municipal", r"(jobs\.toronto\.ca|jobs\.ottawa\.ca|careers\.ottawa\.ca|jobs\.mississauga\.ca)"),
    ("applytoeducation", r"(applytoeducation\.com)"),
    ("healthcare_board", r"(healthcarejobs\.ca|hireonline\.ca|careers\.healthforceontario\.ca)"),
]
_COMPILED = [(kind, re.compile(pat, re.I)) for kind, pat in PATTERNS]
_STOP_SLUGS = {"embed", "v1", "api", "jobs", "careers", "search", "www", "job", "en", "fr", "apply"}
_SUFFIXES = r"\b(inc|incorporated|ltd|limited|llc|llp|corp|corporation|co|company|canada|group|the)\b"


def detect(html_text: str) -> list[tuple[str, str]]:
    """Every (ATS kind, slug) linked from a page, in first-seen order; slug is "" when the link names none."""
    seen: list[tuple[str, str]] = []
    for kind, rx in _COMPILED:
        for m in rx.finditer(html_text):
            slug = (m.group(1) or "").rstrip(".").strip() if m.groups() else ""
            if kind in READABLE and slug.lower() in _STOP_SLUGS:
                continue
            item = (kind, slug)
            if item not in seen:
                seen.append(item)
    return seen


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def slug_guesses(name: str, domain: str | None = None, limit: int = 3) -> list[str]:
    """Likely board slugs: "Unity Health Toronto" -> unityhealthtoronto, unity-health-toronto; a domain's first
    label (uhn.ca -> uhn). Legal suffixes are dropped ("Acme Inc." -> acme)."""
    base = re.sub(r"&", " and ", _ascii(name))
    words = re.sub(_SUFFIXES, " ", re.sub(r"[^a-z0-9 ]+", " ", base)).split() or re.sub(r"[^a-z0-9 ]+", " ",
                                                                                         base).split()
    out: list[str] = []
    if domain:
        label = _ascii(domain).removeprefix("www.").split(".")[0]
        if label and label not in _STOP_SLUGS:
            out.append(label)
    if words:
        out += ["".join(words), "-".join(words)]
    uniq = []
    for slug in out:
        if slug and slug not in uniq:
            uniq.append(slug)
    return uniq[:limit]


def probe(web: Web, kind: str, slug: str) -> int | None:
    """Open postings on that ATS board, or None when the board does not exist (or the API did not answer).

    SmartRecruiters answers 200 with zero postings for ANY name, so a board there counts only with postings."""
    try:
        data = web.get_json(PROBE_URLS[kind].format(slug=slug), PROBE_PARAMS[kind])
    except FetchError:
        return None
    if kind == "greenhouse":
        return len(data.get("jobs", [])) if isinstance(data, dict) else None
    if kind == "lever":
        return len(data) if isinstance(data, list) else None
    if kind == "ashby":
        return len(data.get("jobs", [])) if isinstance(data, dict) else None
    total = data.get("totalFound", 0) if isinstance(data, dict) else 0
    return total or None


def adapter(kind: str, slug: str, company: str, web: Web, max_postings: int = 25):
    """The normal ingest adapter for a readable ATS board, Canada-only, with its requests through `web`."""
    if kind == "greenhouse":
        return GreenhouseSource(slug, company, get_json=web.get_json)
    if kind == "lever":
        return LeverSource(slug, company, get_json=web.get_json)
    if kind == "ashby":
        return AshbySource(slug, company, get_json=web.get_json)
    if kind == "smartrecruiters":
        return SmartRecruitersSource(slug, company, get_json=web.get_json, max_postings=max_postings)
    raise ValueError(f"no adapter for {kind}")


def board_is_theirs(name: str, domain: str | None, raws: list) -> bool:
    """Does a board found by GUESSING a slug belong to this employer? Slugs collide: "universityoftoronto" on
    Greenhouse was another company's intern board. True when the employer's name (or the acronym in brackets,
    or its domain) appears in a posting's company field or the start of its description."""
    from ingest.discovery.companies import name_key
    from ingest.normalize import html_to_text

    m = re.search(r"\(([^)]+)\)", name)
    phrases = {name_key(re.sub(r"\([^)]*\)", " ", name)), name_key(m.group(1)) if m else ""} - {""}
    for raw in raws[:25]:
        text = f" {name_key(raw.company)} {name_key(html_to_text(raw.description_html or '')[:5000])} "
        if any(f" {p} " in text for p in phrases):
            return True
        if domain and domain in (raw.description_html or ""):
            return True
    return False
