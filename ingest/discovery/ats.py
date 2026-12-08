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
    ("oracle", r"([a-z0-9-]+)\.fa\.[a-z0-9-]+\.oraclecloud\.com"),  # Oracle Recruiting Cloud (some hospitals)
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


# ---------------------------------------------------------------------- JavaScript-built ATS sites (headless mode)
_WORKDAY = re.compile(r"https://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)",
                      re.I)
_WD_SKIP = {"wday", "job", "jobs", "login", "apply"}


def workday_site(url: str) -> tuple[str, str, str] | None:
    """(host, tenant, site) from a Workday careers link such as
    https://acme.wd3.myworkdayjobs.com/en-US/Acme_Careers/job/...; None when the link names no site."""
    m = _WORKDAY.match(url)
    if not m or m.group(3).lower() in _WD_SKIP:
        return None
    return f"{m.group(1).lower()}.{m.group(2).lower()}.myworkdayjobs.com", m.group(1).lower(), m.group(3)


def read_workday(web: Web, url: str, role: str, company: str, limit: int = 20) -> list:
    """Postings from Workday's own public job-list endpoint, the one its careers page calls from the browser
    (POST /wday/cxs/<tenant>/<site>/jobs, searched for the role). Only when robots.txt allows that path, through
    the same checks as every request; [] when the endpoint did not answer. The list has no description."""
    from ingest.contracts import RawPosting

    site = workday_site(url)
    if site is None:
        return []
    host, tenant, name = site
    try:
        data = web.post_json(f"https://{host}/wday/cxs/{tenant}/{name}/jobs",
                             {"appliedFacets": {}, "limit": limit, "offset": 0, "searchText": role})
    except FetchError:
        return []
    out = []
    for jp in (data.get("jobPostings") or []) if isinstance(data, dict) else []:
        path = jp.get("externalPath") or ""
        title = " ".join(str(jp.get("title") or "").split())
        if not title or not path.startswith("/"):
            continue
        out.append(RawPosting(source="discovery", source_id=f"workday:{tenant}:{path}"[:200],
                              url=f"https://{host}/{name}{path}", title=title, company=company,
                              location_text=jp.get("locationsText") or None,
                              raw={"page": url, "posted": jp.get("postedOn")}))
    return out


def search_url(kind: str, url: str, role: str) -> str | None:
    """The ATS's own job search for the role, when its address is known and plain (Taleo, iCIMS), else None."""
    from urllib.parse import quote_plus, urlsplit

    parts = urlsplit(url)
    if kind == "taleo":
        m = re.search(r"/careersection/([^/]+)/", parts.path)
        if m:
            return f"https://{parts.hostname}/careersection/{m.group(1)}/jobsearch.ftl?keyword={quote_plus(role)}"
    if kind == "icims" and parts.hostname:
        return f"https://{parts.hostname}/jobs/search?ss=1&searchKeyword={quote_plus(role)}"
    return None


_ORACLE = re.compile(r"https://([a-z0-9-]+\.fa\.[a-z0-9-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/"
                     r"([a-z]{2})/sites/([A-Za-z0-9_-]+)", re.I)


def read_oracle(web: Web, url: str, role: str, company: str, limit: int = 25) -> list:
    """Postings from Oracle Recruiting Cloud's public requisition endpoint, the one its career site calls from the
    browser (GET /hcmRestApi/resources/latest/recruitingCEJobRequisitions, searched for the role). The site's
    number (e.g. CX_1) is read from the career page itself. Same checks as every request, robots.txt first."""
    from urllib.parse import urlencode

    from ingest.contracts import RawPosting

    m = _ORACLE.match(url)
    if not m:
        return []
    host, lang, site = m.group(1).lower(), m.group(2), m.group(3)
    home = web.get(f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site}")
    number = re.search(r'data-sitenumber="([A-Za-z0-9_]+)"', home.text) if home and home.status == 200 else None
    if not number:
        return []
    finder = f'findReqs;siteNumber={number.group(1)},keyword="{role}",limit={limit},sortBy=POSTING_DATES_DESC'
    query = urlencode({"onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder})
    try:
        data = web.get_json(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?{query}")
    except FetchError:
        return []
    items = data.get("items") if isinstance(data, dict) else None
    out = []
    for req in (items[0].get("requisitionList") or []) if items else []:
        title = " ".join(str(req.get("Title") or "").split())
        if not title or not req.get("Id"):
            continue
        description = " ".join(str(req.get(k) or "") for k in ("ShortDescriptionStr", "ExternalResponsibilitiesStr",
                                                                  "ExternalQualificationsStr"))
        out.append(RawPosting(source="discovery", source_id=f"oracle:{host.split('.')[0]}:{req['Id']}",
                              url=f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site}/job/{req['Id']}",
                              title=title, company=company, location_text=req.get("PrimaryLocation") or None,
                              description_html=description.strip(), raw={"page": url, "posted": req.get("PostedDate")}))
    return out
