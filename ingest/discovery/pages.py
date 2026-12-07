"""Read a fetched web page: its text, links and schema.org JobPosting JSON-LD; turn a JobPosting into a
RawPosting; and classify the page as one posting, a listing of postings, or neither.

JSON-LD is preferred because employers publish it for search engines' job features, so it is structured and
meant to be read by machines (title, hiring organisation, address, description, dates). The same schema.org
JobPosting written as HTML microdata (`itemtype="http://schema.org/JobPosting"`, used by SAP SuccessFactors
career sites, e.g. a large university's) is read into the same shape. Only when a page has neither is the
local model asked to classify it, from the page title and the first part of its text.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from ingest.contracts import RawPosting

LLM = Callable[[str], str]  # prompt -> the model's text (llm.py); tests pass a fake
_SKIP_TEXT = {"script", "style", "noscript", "svg", "template"}
_JOB_HREF = re.compile(r"/(jobs?|careers?|postings?|positions?|vacanc\w*|opportunit\w*|requisitions?|openings?|"
                       r"emplois?|carrieres?)/[^/?#]*[a-z0-9-]{3,}|[?&](job|jobid|req|requisition|posting)[_-]?id=|"
                       r"/job-?details?/|/jobdetails|/view-job|/job/\d+", re.I)
_CAREERS_TEXT = re.compile(r"\b(careers?|jobs?|join (our|the) team|work (with|for) us|employment|opportunities|"
                           r"current (openings|vacancies)|job postings|carrières|emplois)\b", re.I)


@dataclass
class ParsedPage:
    url: str
    title: str = ""
    text: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)  # (absolute url, anchor text)
    jsonld: list = field(default_factory=list)  # every parsed JSON-LD object (lists and @graph flattened)


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.text, self.links, self.scripts = "", [], [], []
        self._skip = 0
        self._in_title = False
        self._ld: list[str] | None = None
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._ld = []
            return
        if tag in _SKIP_TEXT:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a" and a.get("href"):
            self._href, self._anchor = a["href"], []
        elif tag in ("p", "br", "li", "div", "h1", "h2", "h3", "tr", "section"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.scripts.append("".join(self._ld))
            self._ld = None
            return
        if tag in _SKIP_TEXT and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._anchor).split())))
            self._href = None

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
        elif self._skip:
            return
        elif self._in_title:
            self.title += data
        else:
            self.text.append(data)
            if self._href is not None:
                self._anchor.append(data)


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_MICRO_PROPS = {"title", "description", "datePosted", "validThrough", "addressLocality", "addressRegion",
                "addressCountry", "hiringOrganization", "employmentType", "url", "jobLocationType"}


class _Microdata(HTMLParser):
    """schema.org JobPosting microdata -> dicts shaped like JSON-LD. Only the properties in _MICRO_PROPS are read;
    a property's value is its `content` attribute, else its text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.postings: list[dict] = []
        self._stack: list[list] = []  # [tag, itemprop or None, text buffer or None, is the JobPosting root]
        self._current: dict | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        prop = a.get("itemprop")
        if self._current is None and "schema.org/JobPosting" in (a.get("itemtype") or ""):
            self._current = {}
            if tag not in _VOID:
                self._stack.append([tag, None, None, True])
            return
        if self._current is not None and prop in _MICRO_PROPS and a.get("content"):
            self._current.setdefault(prop, a["content"].strip())
            prop = None
        if tag not in _VOID:
            wanted = self._current is not None and prop in _MICRO_PROPS
            self._stack.append([tag, prop if wanted else None, [] if wanted else None, False])

    def handle_endtag(self, tag):
        if not any(entry[0] == tag for entry in self._stack):
            return
        while self._stack:
            entry = self._stack.pop()
            if entry[2] is not None and self._current is not None:
                value = " ".join("".join(entry[2]).split())
                if value:
                    self._current.setdefault(entry[1], value)
            if entry[3] and self._current is not None:
                self.postings.append(self._current)
                self._current = None
            if entry[0] == tag:
                break

    def handle_data(self, data):
        for entry in self._stack:
            if entry[2] is not None:
                entry[2].append(data + ("\n" if entry[1] == "description" else ""))


def _microdata_postings(html_text: str) -> list[dict]:
    if "schema.org/JobPosting" not in html_text:
        return []
    parser = _Microdata()
    try:
        parser.feed(html_text)
    except Exception:  # noqa: BLE001
        pass
    out = []
    for m in parser.postings:
        if not m.get("title"):
            continue
        address = {k: m[k] for k in ("addressLocality", "addressRegion", "addressCountry") if m.get(k)}
        # the organisation's element often holds its name AND its web address as text: keep the name
        org = re.split(r"https?://", m.get("hiringOrganization") or "")[0].strip()
        out.append({"@type": "JobPosting", "title": m["title"], "description": m.get("description", ""),
                    "datePosted": m.get("datePosted"), "validThrough": m.get("validThrough"),
                    "hiringOrganization": {"name": org}, "jobLocationType": m.get("jobLocationType"),
                    "jobLocation": {"address": address} if address else None, "url": m.get("url"),
                    "_from": "microdata"})
    return out


def _flatten(obj) -> list:
    if isinstance(obj, list):
        return [x for item in obj for x in _flatten(item)]
    if isinstance(obj, dict):
        return [obj, *[x for x in _flatten(obj.get("@graph", [])) if x is not obj]]
    return []


def parse(url: str, html_text: str) -> ParsedPage:
    p = _Parser()
    try:
        p.feed(html_text)
    except Exception:  # noqa: BLE001 - a broken page still gives what was parsed so far
        pass
    jsonld = []
    for script in p.scripts:
        try:
            jsonld += _flatten(json.loads(script.strip()))
        except ValueError:
            continue
    jsonld += _microdata_postings(html_text)
    links = []
    for href, anchor in p.links:
        absolute = urljoin(url, href.strip())
        if absolute.startswith(("http://", "https://")):
            links.append((absolute.split("#")[0], anchor))
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.text))
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    return ParsedPage(url, " ".join(p.title.split()), text, links, jsonld)


def _is_type(obj: dict, name: str) -> bool:
    t = obj.get("@type")
    return name in (t if isinstance(t, list) else [t])


def job_postings(page: ParsedPage) -> list[dict]:
    """JobPosting objects in the page's JSON-LD, including those inside an ItemList."""
    out = []
    for obj in page.jsonld:
        if _is_type(obj, "JobPosting"):
            out.append(obj)
        elif _is_type(obj, "ItemList"):
            for el in obj.get("itemListElement") or []:
                item = el.get("item", el) if isinstance(el, dict) else None
                if isinstance(item, dict) and _is_type(item, "JobPosting"):
                    out.append(item)
    return out


def _first(value):
    return value[0] if isinstance(value, list) and value else value


def _location(jp: dict) -> str | None:
    """"Toronto, ON, CA" from jobLocation.address; "Remote" when the posting says TELECOMMUTE."""
    parts = []
    for loc in jp.get("jobLocation") if isinstance(jp.get("jobLocation"), list) else [jp.get("jobLocation")]:
        address = (loc or {}).get("address") if isinstance(loc, dict) else None
        if isinstance(address, str):
            parts.append(address)
        elif isinstance(address, dict):
            country = address.get("addressCountry")
            country = country.get("name") if isinstance(country, dict) else country
            bits = [address.get("addressLocality"), address.get("addressRegion"), country]
            parts.append(", ".join(str(b) for b in bits if b))
    text = "; ".join(p for p in parts if p)
    if "TELECOMMUTE" in str(jp.get("jobLocationType", "")).upper():
        text = f"Remote{', ' + text if text else ''}"
    return text or None


def _date(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def jsonld_to_raw(jp: dict, page_url: str, fallback_company: str = "") -> RawPosting | None:
    """A RawPosting (source "discovery") from one JobPosting object, or None without a title."""
    title = " ".join(str(jp.get("title") or jp.get("name") or "").split())
    if not title:
        return None
    org = _first(jp.get("hiringOrganization"))
    company = (org.get("name") if isinstance(org, dict) else org) or fallback_company or urlsplit(page_url).hostname
    url = jp.get("url") if isinstance(jp.get("url"), str) and jp["url"].startswith("http") else page_url
    raw = {"page": page_url}
    deadline = _date(jp.get("validThrough"))
    if deadline:
        raw["deadline"] = deadline
    key = hashlib.sha256(f"{url}|{title}".encode()).hexdigest()[:20]
    return RawPosting(source="discovery", source_id=f"jsonld:{key}", url=url, title=title, company=str(company),
                      location_text=_location(jp), description_html=str(jp.get("description") or ""),
                      published_at=_date(jp.get("datePosted")), raw=raw)


def job_links(page: ParsedPage, limit: int = 8, prefer: re.Pattern | None = None) -> list[str]:
    """Links that look like ONE job (…/job/<title>/<id>, ?jobId=…). Links whose text or URL matches `prefer`
    (the role being searched) come first, then those with a numeric id."""
    found: dict[str, str] = {}
    for url, anchor in page.links:
        if _JOB_HREF.search(url) and url.rstrip("/") != page.url.rstrip("/"):
            found.setdefault(url, anchor)

    def rank(url: str) -> tuple[int, int]:
        said = f"{found[url]} {unquote(url).replace('-', ' ')}"
        return (0 if prefer and prefer.search(said) else 1,
                0 if re.search(r"\d{4,}", urlsplit(url).path + urlsplit(url).query) else 1)

    return sorted(found, key=rank)[:limit]


_LISTING_TEXT = re.compile(
    r"\b(all (jobs|opportunities|openings|postings|positions)|current (opportunities|openings|vacancies|postings|"
    r"positions)|view (all )?(jobs|openings|opportunities|positions)|search (all )?jobs|"
    r"job (openings|postings|opportunities|board|search)|open (positions|roles)|"
    r"(staff|career|job|employment) opportunities|see (all )?(open )?(jobs|positions|roles))\b", re.I)


def listing_links(page: ParsedPage, limit: int = 2) -> list[str]:
    """Links to the careers site's list of open jobs ("All Opportunities", "Current openings"), for one more hop
    when the careers landing page itself links no single job."""
    out = []
    for url, anchor in page.links:
        if _LISTING_TEXT.search(anchor) and url.rstrip("/") != page.url.rstrip("/") and url not in out:
            out.append(url)
    return out[:limit]


_BEST_ANCHORS = {"careers", "career", "jobs", "work with us", "work for us", "join our team", "join us", "employment",
                 "career opportunities", "job opportunities", "current opportunities", "employment opportunities",
                 "job postings", "current openings", "carrières", "emplois", "careers at"}
_NOT_EMPLOYER = re.compile(r"career[-_ ]?(support|services?|centre|center|development|exploration|education|fair|"
                           r"advice|resources|outcomes|readiness|pathways)|alumni|students?/|/study/|experiential|"
                           r"co-?op-?program|news|blog", re.I)


def careers_links(page: ParsedPage, limit: int = 3) -> list[str]:
    """The employer's own careers links on a homepage, best first: an anchor that says exactly "Careers" (or
    "Jobs", "Work with us"...), then a /careers or /jobs path. Career-services pages for students and alumni
    ("career-support", "career centre") are not the employer's jobs and are skipped."""
    scored = []
    for url, anchor in page.links:
        path = urlsplit(url).path.lower()
        if _NOT_EMPLOYER.search(url) or _NOT_EMPLOYER.search(anchor):
            continue
        text = anchor.lower().strip(" ›»>")
        if text in _BEST_ANCHORS:
            score = 3
        elif re.search(r"/(careers?|jobs|employment|join-us|work-with-us|carrieres|emplois)(/|$)", path):
            score = 2
        elif _CAREERS_TEXT.search(anchor):
            score = 1
        else:
            continue
        scored.append((-score, len(scored), url))
    out = []
    for _s, _i, url in sorted(scored):
        if url not in out:
            out.append(url)
    return out[:limit]


CLASSIFY_PROMPT = """You read one web page and say what it is. Answer with JSON only:
{{"kind": "posting" | "listing" | "neither", "title": "<job title or empty>", "company": "<employer or empty>",
"location": "<city, province or empty>"}}
- "posting": the page is ONE specific open job (a job title, duties or qualifications, how to apply).
- "listing": the page lists SEVERAL jobs or is a job search / careers index.
- "neither": anything else (an article, salary data, a course, a company home page, a login page), and a job page
  that says the job is no longer available, closed or expired.

Page title: {title}
Page URL: {url}
Page text (start):
{text}
"""


_CLOSED = re.compile(r"(job|position|posting|vacancy) (is|has) (no longer available|expired|been filled|closed)|"
                     r"no longer accepting applications|this (job|posting) (is|has) (closed|expired)", re.I)


def _parse_json_object(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        value = json.loads(m.group(0))
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def classify_page(page: ParsedPage, llm: LLM | None) -> dict:
    """{"kind": posting|listing|neither, "method": jsonld|llm|heuristic, "postings": [JobPosting dicts], ...}."""
    found = job_postings(page)
    if len(found) == 1:
        return {"kind": "posting", "method": "jsonld", "postings": found}
    if len(found) > 1:
        return {"kind": "listing", "method": "jsonld", "postings": found}
    if _CLOSED.search(page.text):  # an expired job page often keeps its title; the notice can sit past the excerpt
        return {"kind": "neither", "method": "closed_notice", "postings": []}
    if llm is None:
        kind = "listing" if len(job_links(page)) >= 3 else "neither"
        return {"kind": kind, "method": "heuristic", "postings": []}
    answer = _parse_json_object(llm(CLASSIFY_PROMPT.format(title=page.title[:200], url=page.url,
                                                           text=page.text[:2500])))
    kind = answer.get("kind") if answer.get("kind") in ("posting", "listing", "neither") else "neither"
    return {"kind": kind, "method": "llm", "postings": [], "title": str(answer.get("title") or "")[:200],
            "company": str(answer.get("company") or "")[:200], "location": str(answer.get("location") or "")[:200]}


def text_to_raw(page: ParsedPage, answer: dict) -> RawPosting | None:
    """A RawPosting from a page the model called a posting (no JSON-LD): the model's title, company and
    location, and the page text as the description. None when the model gave no title."""
    title = " ".join((answer.get("title") or "").split())
    if not title:
        return None
    key = hashlib.sha256(f"{page.url}|{title}".encode()).hexdigest()[:20]
    company = answer.get("company") or (urlsplit(page.url).hostname or "").removeprefix("www.")
    return RawPosting(source="discovery", source_id=f"page:{key}", url=page.url, title=title, company=company,
                      location_text=answer.get("location") or None, raw={"page": page.url,
                                                                         "description": page.text[:20000]})
