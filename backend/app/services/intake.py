"""Check-a-job intake: turn pasted text, Markdown, a link or a file into plain posting text.

The result feeds the existing private analyze path (`services.jobs.analyze_private`), so a job checked
from a file or a link is stored exactly like a pasted one: scope=private, owned by the caller.

What it accepts, and how each one is read (all offline except the link fetch):

| Input            | How it is read                                                              |
|------------------|-----------------------------------------------------------------------------|
| text / Markdown  | as pasted; Markdown marks are removed, the first heading becomes the title  |
| link (https)     | only from the allowlisted job boards below, then read like HTML/PDF         |
| PDF              | pypdf (magic bytes `%PDF`)                                                  |
| DOCX             | python-docx (magic bytes `PK`), paragraphs and table cells                 |
| TXT / MD         | UTF-8 (or Windows-1252) text, refused if it contains NUL bytes (binary)     |
| HTML (file/paste)| stdlib `html.parser`; JSON-LD JobPosting data is preferred when present     |
| images           | refused with a clear message: there is no offline OCR in the dependencies   |

Links (docs/CONTRACTS.md, "Check a job"): only https links to the job boards in ALLOWED_HOSTS
(Greenhouse, Lever, Ashby, SmartRecruiters) are fetched; any other site, LinkedIn included, gets a 422
`url_not_supported` that asks for the text (or the page's HTML) instead. For an allowed link: port 443 only,
no user:password, the name is resolved ONCE and every address must be public (no private, loopback,
link-local/metadata, carrier-NAT, multicast or reserved ranges), and the request is sent to that checked
address (Host and TLS SNI keep the name), so a DNS-rebinding answer can't swap it. At most MAX_REDIRECTS
redirects, each one checked again (a redirect off the allowlist is refused), FETCH_TIMEOUT_S for the whole
download and a MAX_PAGE_BYTES cap. Pages that come back empty or behind a sign-in get a friendly error.

Pasted HTML (a page's source) is read like an .html file: the stdlib parser only collects text, so
nothing in it runs; scripts, styles and page chrome are dropped.

Tests inject a fake `Fetcher` through the `get_fetcher` dependency, so they never touch the network.
Posting text is never logged: only the input kind and sizes are.
"""

from __future__ import annotations

import html
import io
import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import Match, Posting, User
from backend.app.observability import log_event, log_http

MIN_CHARS = 50  # same floor as AnalyzeIn.text
MAX_CHARS = 20_000  # same ceiling as AnalyzeIn.text; longer documents are cut, and the response says so
MAX_REDIRECTS = 3
FETCH_TIMEOUT_S = 8.0
MAX_PAGE_BYTES = 2 * 1024 * 1024  # a job page is far smaller; this only stops a huge or endless download

SUPPORTED = "PDF, DOCX, TXT, MD or HTML"
UNREADABLE_PAGE = "Couldn't read that page. Paste the text instead."
TEXT_EXTS = {".txt": "txt", ".text": "txt", ".md": "md", ".markdown": "md", ".html": "html", ".htm": "html"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".svg"}
OTHER_FORMATS = {".doc", ".rtf", ".odt", ".pages", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".exe"}  # refused plainly
IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"II*\x00", b"MM\x00*")


@dataclass
class Intake:
    """Plain posting text plus what could be read about it. title/company are None when not found;
    analyze_private then falls back to the first line and "Unknown company"."""

    text: str
    kind: str  # text | markdown | url | pdf | docx | txt | md | html
    title: str | None = None
    company: str | None = None
    url: str | None = None
    truncated: bool = False


# ------------------------------------------------------------------ fetcher (injectable)
@dataclass
class FetchResult:
    """One HTTP hop. `body` is at most the cap plus one chunk, so the caller can tell it was cut."""

    status: int
    headers: dict[str, str]  # lower-case names
    body: bytes


class Fetcher(Protocol):
    """What intake needs from the network: resolve a host once, and GET one URL from the address that was
    checked (`ip`), without following redirects."""

    def resolve(self, host: str) -> list[str]: ...

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> FetchResult: ...


class HttpFetcher:
    """The real fetcher (httpx, already a dependency).

    DNS-rebinding guard: the request is sent to the address check_url resolved and approved, never to a new
    lookup. The URL's host is swapped for that address, and the board's name travels in the Host header and in
    TLS SNI (`sni_hostname`), so the server answers as usual and the certificate is still checked against the
    board's name. Redirects are NOT followed here: fetch_url follows them itself so every hop is re-checked.
    Proxy variables are ignored (trust_env=False): a proxy would do its own lookup."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.transport = transport  # tests pass an httpx.MockTransport; None = the real network

    def resolve(self, host: str) -> list[str]:
        try:
            return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
        except (socket.gaierror, UnicodeError):
            return []

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> FetchResult:
        parts = urlsplit(url)
        host = parts.hostname or ""
        pinned = urlunsplit(("https", f"[{ip}]" if ":" in ip else ip, parts.path or "/", parts.query, ""))
        headers = {"Host": host, "User-Agent": "AutoCV-Calibrada/1.0 (job posting reader)",
                   "Accept": "text/html,text/plain,application/pdf,application/json"}
        deadline = time.monotonic() + timeout  # httpx's timeout is per read; this caps the whole download
        with httpx.Client(transport=self.transport, follow_redirects=False, timeout=timeout, trust_env=False) as c:
            with c.stream("GET", pinned, headers=headers, extensions={"sni_hostname": host}) as resp:
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:  # stop reading: the caller refuses it as too large
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("the page kept sending past the time limit")
                return FetchResult(resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, bytes(body))


def get_fetcher() -> Fetcher:
    """FastAPI dependency; tests replace it with app.dependency_overrides[get_fetcher]."""
    return HttpFetcher()


# ------------------------------------------------------------------ URL safety: the allowlist
# Job boards whose public job pages we can read without a browser (checked on real postings, 2026-12-07).
# Hosts are matched exactly: no wildcard, so "evil.jobs.lever.co" or "jobs.lever.co.example" are refused.
ALLOWED_HOSTS = {
    "boards.greenhouse.io": "greenhouse",  # read through the public job API below, not the page
    "job-boards.greenhouse.io": "greenhouse",
    "boards-api.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",  # server-rendered page
    "jobs.ashbyhq.com": "ashby",  # JSON-LD JobPosting in the page
    "jobs.smartrecruiters.com": "smartrecruiters",  # server-rendered page
}
BOARD_NAMES = "Greenhouse, Lever, Ashby and SmartRecruiters"
LINKEDIN_HOSTS = ("linkedin.com", "lnkd.in")  # later phase (AGENTS.md): never scraped in Phase 1
GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{job_id}"
NOT_SUPPORTED = f"We can only open job links from {BOARD_NAMES}. Paste the text instead."


@dataclass
class Target:
    """A URL that passed check_url, with the one address it will be fetched from."""

    url: str
    host: str
    ip: str


# NAT64 prefixes (RFC 6052 well-known, RFC 8215 local-use): the gateway turns the last 32 bits into an IPv4
# address, which may be private or loopback. Python counts 64:ff9b::/96 as global, so they are refused here.
NAT64_NETWORKS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


def _public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.split("%")[0])  # drop an IPv6 zone id
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:  # ::ffff:127.0.0.1 is 127.0.0.1
        ip = ip.ipv4_mapped
    if any(ip in net for net in NAT64_NETWORKS):  # 64:ff9b::7f00:1 reaches 127.0.0.1 through a NAT64 gateway
        return False
    return ip.is_global and not ip.is_multicast


def _pick_address(addresses: list[str]) -> str:
    """IPv4 first: many hosts (and containers) have no IPv6 route."""
    return next((a for a in addresses if ":" not in a), addresses[0])


def check_url(url: str, fetcher: Fetcher) -> Target:
    """Return where to fetch the URL from, else raise a plain AppError. Run on EVERY redirect hop.

    Order: well-formed, https, no user:password, port 443, host on the allowlist, then resolve the name ONCE
    and refuse it if any address is not public (private, loopback, link-local such as the cloud metadata
    169.254.169.254, carrier NAT, multicast, reserved). The approved address is pinned in the Target."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as e:
        raise AppError(400, "bad_url", "That link doesn't look right. Copy it again, or paste the text.") from e
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or not host:
        raise AppError(400, "bad_url", "Use the job's https:// link, or paste the text.")
    if parts.username or parts.password:
        raise AppError(400, "url_not_allowed", "Links with a user name or password can't be opened. Paste the text.")
    if port is not None and port != 443:
        raise AppError(400, "url_not_allowed", "That link uses an unusual port. Paste the text instead.")
    if any(host == b or host.endswith("." + b) for b in LINKEDIN_HOSTS):
        raise AppError(422, "url_not_supported", "LinkedIn pages can't be read here. Paste the text instead.")
    if host not in ALLOWED_HOSTS:
        raise AppError(422, "url_not_supported", NOT_SUPPORTED)
    addresses = fetcher.resolve(host)
    if not addresses:
        raise AppError(422, "url_unreadable", "Couldn't reach that site. Check the link, or paste the text.")
    if not all(_public_ip(a) for a in addresses):
        raise AppError(400, "url_not_allowed", "That link points to a private network. Use a public job page.")
    return Target(url=url.strip(), host=host, ip=_pick_address(addresses))


def _follow(target: Target, fetcher: Fetcher) -> tuple[str, FetchResult]:
    """GET the target, following at most MAX_REDIRECTS redirects; each hop must pass check_url again, so a
    board can't redirect us off the allowlist or onto a private address."""
    for _hop in range(MAX_REDIRECTS + 1):
        start = time.perf_counter()
        try:
            res = fetcher.get(target.url, target.ip, MAX_PAGE_BYTES, FETCH_TIMEOUT_S)
        except AppError:
            raise
        except Exception as e:  # noqa: BLE001 - timeouts, TLS and connection errors all mean the same here
            log_http("intake", target.host, None, (time.perf_counter() - start) * 1000, e, hop=_hop)
            raise AppError(422, "url_unreadable", "That page didn't answer in time. Paste the text instead.") from e
        log_http("intake", target.host, res.status, (time.perf_counter() - start) * 1000, hop=_hop,
                 body_bytes=len(res.body))
        if res.status not in (301, 302, 303, 307, 308):
            return target.url, res
        location = res.headers.get("location")
        if not location:
            raise AppError(422, "url_unreadable", UNREADABLE_PAGE)
        target = check_url(urljoin(target.url, location), fetcher)
    raise AppError(422, "url_unreadable", "That link redirects too many times. Paste the text instead.")


def _check_answer(res: FetchResult) -> None:
    if res.status in (401, 403):
        raise AppError(422, "url_unreadable", "That page needs a sign-in. Paste the text instead.")
    if res.status == 404:
        raise AppError(422, "url_unreadable", "That page wasn't found. Check the link, or paste the text.")
    if res.status != 200:
        raise AppError(422, "url_unreadable", UNREADABLE_PAGE)
    if len(res.body) > MAX_PAGE_BYTES:
        raise AppError(413, "page_too_large", "That page is too large to read. Paste the text instead.")


def _greenhouse_api(url: str) -> str | None:
    """The job API URL for a Greenhouse job link, or None when the link is not one job.
    /<token>/jobs/<id>, /embed/job_app?for=<token>&token=<id> and the API URL itself are understood."""
    parts = urlsplit(url)
    m = re.fullmatch(r"(?:/v1/boards)?/([A-Za-z0-9_-]+)/jobs/(\d+)/?", parts.path)
    if m and m.group(1) != "embed":
        return GREENHOUSE_API.format(token=m.group(1), job_id=m.group(2))
    query = parse_qs(parts.query)
    token, job_id = (query.get("for") or [""])[0], (query.get("token") or [""])[0]
    if parts.path.rstrip("/") == "/embed/job_app" and re.fullmatch(r"[A-Za-z0-9_-]+", token) and job_id.isdigit():
        return GREENHOUSE_API.format(token=token, job_id=job_id)
    return None


def _read_greenhouse(target: Target, fetcher: Fetcher) -> Intake:
    """Greenhouse job pages often redirect to the employer's own careers site (off the allowlist, and often
    behind a bot check), so the job is read from the public Job Board API that ingest/sources/greenhouse.py
    already uses. The JSON is parsed, never run; its (escaped) HTML goes through the same parser as a page,
    so scripts and styles in it are dropped."""
    api = _greenhouse_api(target.url)
    if api is None:
        raise AppError(422, "url_unreadable", ONE_JOB)
    _, res = _follow(check_url(api, fetcher), fetcher)
    _check_answer(res)
    try:
        job = json.loads(res.body)
    except ValueError as e:
        raise AppError(422, "url_unreadable", UNREADABLE_PAGE) from e
    if not isinstance(job, dict):
        raise AppError(422, "url_unreadable", UNREADABLE_PAGE)
    title = _clean_label(str(job.get("title") or ""))
    location = (job.get("location") or {}).get("name") if isinstance(job.get("location"), dict) else None
    content = _HTMLText()
    content.feed(html.unescape(str(job.get("content") or "")))  # Greenhouse escapes the HTML inside the JSON
    content.close()
    text = _tidy("\n".join(x for x in (title, location, content.text()) if x))
    return Intake(text=text, kind="html", title=title, company=_clean_label(str(job.get("company_name") or "")))


ONE_JOB = "Open one job on that board and paste its link, or paste the text."


def fetch_url(url: str, fetcher: Fetcher) -> Intake:
    """Read a job from an allowlisted board (following at most MAX_REDIRECTS, each hop re-checked)."""
    target = check_url(url, fetcher)
    if ALLOWED_HOSTS[target.host] == "greenhouse":
        intake = _read_greenhouse(target, fetcher)
        current = target.url
    else:
        # Lever, Ashby and SmartRecruiters job links are /<company>/<job id>[/...]; /<company> alone is the
        # board's list of jobs, which would be scored as one job titled "<Company> jobs".
        if len([seg for seg in urlsplit(target.url).path.split("/") if seg]) < 2:
            raise AppError(422, "url_unreadable", ONE_JOB)
        current, res = _follow(target, fetcher)
        _check_answer(res)
        ctype = res.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype == "application/pdf" or res.body.startswith(b"%PDF"):
            intake = _read_pdf(res.body)
        elif ctype in ("text/plain", "text/markdown"):
            intake = from_text(_decode(res.body))
        elif ctype in ("text/html", "application/xhtml+xml", "") and not res.body.startswith(IMAGE_MAGIC):
            intake = read_html(_decode(res.body))
        else:
            raise AppError(422, "url_unreadable", UNREADABLE_PAGE)
    if _looks_like_login_wall(intake.text):
        raise AppError(422, "url_unreadable", "That page needs a sign-in. Paste the text instead.")
    intake.kind, intake.url = "url", current
    return intake


def _looks_like_login_wall(text: str) -> bool:
    """A short page that is mostly a sign-in prompt, or no readable text at all."""
    clean = text.strip()
    if len(clean) < MIN_CHARS:
        return True
    return len(clean) < 600 and re.search(r"\b(sign|log)\s?in\b", clean, re.I) is not None


# ------------------------------------------------------------------ HTML
class _HTMLText(HTMLParser):
    """Readable text from HTML with the standard library: drops scripts, styles and page chrome, keeps line
    breaks at block tags, and collects <title>, og: meta tags and JSON-LD blocks."""

    SKIP = {"script", "style", "noscript", "svg", "template", "nav", "footer", "header", "form", "button", "iframe"}
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article",
             "table", "dd", "dt", "blockquote", "pre", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.in_title = False
        self.title = ""
        self.h1 = ""
        self.in_h1 = False
        self.meta: dict[str, str] = {}
        self.jsonld: list[str] = []
        self._ld: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._ld = []
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:title", "og:site_name", "og:description"):
                self.meta[key] = a.get("content", "").strip()
        if tag == "h1":
            self.in_h1 = True
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.jsonld.append("".join(self._ld))
            self._ld = None
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self.in_title = False
        if tag == "h1":
            self.in_h1 = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
            return
        if self.in_title:
            self.title += data
            return
        if self.skip_depth:
            return
        if self.in_h1:
            self.h1 += data
        self.parts.append(data)

    def text(self) -> str:
        return _tidy("".join(self.parts))


def _tidy(text: str) -> str:
    """Collapse runs of spaces and blank lines; keep single line breaks."""
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.replace("\r", "").split("\n")]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def _jobposting(blocks: list[str]) -> dict | None:
    """The first schema.org JobPosting in the page's JSON-LD, if any (many job boards publish one)."""
    for raw in blocks:
        try:
            data = json.loads(raw, strict=False)  # real pages put raw newlines inside strings
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop(0)
            if not isinstance(item, dict):
                continue
            kind = item.get("@type")
            if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                return item
            stack.extend(item.get("@graph", []) if isinstance(item.get("@graph"), list) else [])
    return None


def read_html(markup: str) -> Intake:
    parser = _HTMLText()
    try:
        parser.feed(markup)
        parser.close()
    except Exception as e:  # noqa: BLE001 - malformed markup
        raise AppError(422, "unreadable_file", "We couldn't read that HTML.") from e
    body = parser.text()
    job = _jobposting(parser.jsonld)
    title = company = None
    if job:
        title = _clean_label(str(job.get("title") or ""))
        org = job.get("hiringOrganization")
        company = _clean_label(str(org.get("name") if isinstance(org, dict) else org or ""))
        desc = job.get("description")
        if isinstance(desc, str) and len(desc) > len(body) * 0.5:
            # The JSON-LD description is the posting without the page's menus: prefer it when it is substantial.
            inner = _HTMLText()
            inner.feed(desc)
            body = _tidy("\n".join(x for x in (title or "", inner.text()) if x))
    # Order of trust: JSON-LD, then a labelled "Company:" line in the text, then the page's own titles.
    guess_t, guess_c = guess_title_company(body)
    og_t, og_c = _split_title(parser.meta.get("og:title", ""))
    tag_t, tag_c = _split_title(parser.title)
    title = title or og_t or _clean_label(parser.h1) or tag_t or guess_t
    company = company or guess_c or og_c or tag_c or _clean_label(parser.meta.get("og:site_name", ""))
    return Intake(text=body, kind="html", title=title, company=company)


_SITE_WORDS = re.compile(r"\b(careers?|jobs?|job board|hiring|greenhouse|lever|workday)\b", re.I)


def _split_title(head: str) -> tuple[str | None, str | None]:
    """'Data Analyst - Northwind Careers' -> ('Data Analyst', 'Northwind'). 'Data Analyst at Northwind' too."""
    head = re.sub(r"\s+", " ", head or "").strip()
    if not head:
        return None, None
    m = re.match(r"^(?:job application for )?(.+?)\s+at\s+(.+)$", head, re.I)
    if m:
        return _clean_label(m.group(1)), _clean_label(_SITE_WORDS.sub("", m.group(2)))
    parts = [p.strip() for p in re.split(r"\s+[|\-–—]\s+", head) if p.strip()]
    if len(parts) >= 2:
        company = _clean_label(_SITE_WORDS.sub("", parts[1]))
        return _clean_label(parts[0]), company
    return _clean_label(head), None


def _clean_label(value: str) -> str | None:
    value = re.sub(r"\s+", " ", value or "").strip(" -|·:,")
    return value[:300] if 2 <= len(value) else None


# ------------------------------------------------------------------ text and Markdown
_MD_HINT = re.compile(r"(^#{1,6}\s)|(\*\*[^*]+\*\*)|(^\s*[-*]\s)|(\[[^\]]+\]\([^)]+\))", re.M)


def strip_markdown(md: str) -> tuple[str, str | None]:
    """Markdown to plain text (keeps list dashes and line breaks). Returns (text, first heading)."""
    heading = None
    out = []
    for line in md.replace("\r", "").split("\n"):
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            line = m.group(1)
            heading = heading or line
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)  # images
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)  # links keep their words
        line = re.sub(r"(\*\*|__)(.+?)\1", r"\2", line)
        line = re.sub(r"(?<![\w*])[*_](\S.*?)[*_](?![\w*])", r"\1", line)
        line = line.replace("`", "")
        line = re.sub(r"^\s*[*+]\s+", "- ", line)
        line = re.sub(r"^\s*>\s?", "", line)
        if re.fullmatch(r"\s*([-*_]\s*){3,}", line):  # horizontal rule
            line = ""
        out.append(line)
    return _tidy("\n".join(out)), _clean_label(heading or "")


_LABELLED = {
    "title": re.compile(r"^\s*(?:job title|title|position|role)\s*[:\-–]\s*(.+)$", re.I | re.M),
    "company": re.compile(r"^\s*(?:company|employer|organi[sz]ation|hiring company)\s*[:\-–]\s*(.+)$", re.I | re.M),
}


def guess_title_company(text: str) -> tuple[str | None, str | None]:
    """Cheap, offline guesses from 'Title: ...' / 'Company: ...' lines or a first line like 'X at Y'.
    The user can correct both after the result (PATCH /v1/analyze/{id})."""
    title = company = None
    m = _LABELLED["title"].search(text[:3000])
    if m:
        title = _clean_label(m.group(1))
    m = _LABELLED["company"].search(text[:3000])
    if m:
        company = _clean_label(m.group(1))
    first = _short_title(next((ln.strip() for ln in text.splitlines() if ln.strip()), ""))
    if first and (not title or not company):
        t, c = _split_title(first) if re.search(r"\s(at|[|\-–—])\s", first) else (first, None)
        title, company = title or t, company or c
    return title, company


def _short_title(line: str) -> str | None:
    """A job title from a first line that is really a sentence. 'Junior Data Analyst in Toronto, hybrid.
    Requirements: ...' -> 'Junior Data Analyst' (the place is shown next to the title on the card anyway).
    Cut at the first sentence end or comma, then at ' in / based in / located in <place>', then at 80
    characters on a word boundary. None when nothing title-like is left."""
    head = re.split(r"[.;:!?](?:\s|$)|,\s", line, maxsplit=1)[0]
    head = re.split(r"\s+(?:based in|located in|in|near)\s+[A-Z]", head, maxsplit=1)[0]
    if len(head) > 80:
        head = head[:80].rsplit(" ", 1)[0]
    return _clean_label(head)


def from_text(raw: str) -> Intake:
    """Pasted text or a .txt/.md body. Markdown is detected by its marks and stripped."""
    if _MD_HINT.search(raw[:5000]) and re.search(r"^#{1,6}\s|\*\*|\]\(", raw[:5000], re.M):
        text, heading = strip_markdown(raw)
        t, c = guess_title_company(text)
        return Intake(text=text, kind="markdown", title=heading or t, company=c)
    text = _tidy(raw)
    t, c = guess_title_company(text)
    return Intake(text=text, kind="text", title=t, company=c)


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ files
def _is_image(data: bytes, ext: str) -> bool:
    return ext in IMAGE_EXTS or data.startswith(IMAGE_MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def _read_pdf(data: bytes) -> Intake:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    s = get_settings()
    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > s.MAX_UPLOAD_PAGES:
            raise AppError(413, "too_many_pages",
                           f"That PDF has {len(reader.pages)} pages; the limit is {s.MAX_UPLOAD_PAGES}.")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except PdfReadError as e:
        raise AppError(422, "unreadable_file", "We couldn't read that PDF. Paste the text instead.") from e
    if not text.strip():
        raise AppError(422, "no_text", "That PDF has no text (is it a scan?). Paste the text instead.")
    text = _tidy(text)
    t, c = guess_title_company(text)
    return Intake(text=text, kind="pdf", title=t, company=c)


def _read_docx(data: bytes) -> Intake:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001 - python-docx raises several types for corrupt files
        raise AppError(422, "unreadable_file", "We couldn't read that DOCX file. Paste the text instead.") from e
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:  # postings often put "Location | Salary" in a table
        for row in table.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
    text = _tidy("\n".join(lines))
    t, c = guess_title_company(text)
    return Intake(text=text, kind="docx", title=t, company=c)


def read_file(data: bytes, filename: str) -> Intake:
    """Validate (size, empty, type by extension AND magic bytes, like the CV upload) and read a file."""
    s = get_settings()
    ext = Path(filename or "").suffix.lower()
    if not data:
        raise AppError(400, "empty_file", "That file is empty.")
    if len(data) > s.MAX_UPLOAD_BYTES:
        raise AppError(413, "file_too_large", f"That file is over {s.MAX_UPLOAD_BYTES // (1024 * 1024)} MiB.")
    if _is_image(data, ext):
        raise AppError(415, "image_not_supported", f"Images can't be read yet. Use {SUPPORTED}, or paste the text.")
    is_pdf, is_zip = data.startswith(b"%PDF"), data.startswith(b"PK")
    # Same rule as the CV upload: a known extension must match its magic bytes.
    if ext == ".pdf" and not is_pdf or ext == ".docx" and not is_zip:
        raise AppError(415, "unsupported_type", "The file content doesn't match its extension.")
    if is_pdf:
        return _read_pdf(data)
    if is_zip:
        if ext not in ("", ".docx"):
            raise AppError(415, "unsupported_type", f"That file type isn't supported. Use {SUPPORTED}.")
        return _read_docx(data)
    if ext in OTHER_FORMATS or b"\x00" in data[:8192]:
        raise AppError(415, "unsupported_type", f"That file type isn't supported. Use {SUPPORTED}.")
    raw = _decode(data)
    kind = TEXT_EXTS.get(ext)
    if kind is None:
        # Unknown or missing extension but readable text: sniff HTML, else treat as text.
        kind = "html" if re.match(r"\s*(<!doctype html|<html)", raw[:500], re.I) else "txt"
    if kind == "html":
        return read_html(raw)
    intake = from_text(raw)
    intake.kind = kind
    return intake


# ------------------------------------------------------------------ one entry point
_URL_ONLY = re.compile(r"^(https?://|www\.)\S+$", re.I)


def looks_like_url(text: str) -> bool:
    return bool(_URL_ONLY.match(text.strip()))


_HTML_START = re.compile(r"\s*<(!doctype\s+html|html|head|body|main|article|section|div|p|h[1-6]|ul|ol|table|span)\b",
                         re.I)


def looks_like_html(text: str) -> bool:
    """Pasted page source or an HTML fragment: it starts with a common tag and closes at least one tag.
    Prose that merely contains a '<' somewhere stays text."""
    return bool(_HTML_START.match(text)) and re.search(r"</[a-z][a-z0-9]*\s*>", text, re.I) is not None


def intake(text: str | None, url: str | None, file_bytes: bytes | None, filename: str | None,
           fetcher: Fetcher) -> Intake:
    """Exactly one of text, url or file. A pasted text that is only a link is read as a link."""
    given = [x for x in (text and text.strip(), url and url.strip(), file_bytes is not None) if x]
    if not given:
        raise AppError(400, "no_input", "Paste a posting or a link, or drop a file.")
    if len(given) > 1:
        raise AppError(400, "too_many_inputs", "Send one thing at a time: text, a link or a file.")
    if file_bytes is not None:
        result = read_file(file_bytes, filename or "")
    else:
        value = (url or text or "").strip()
        if url or looks_like_url(value):
            if value.lower().startswith("www."):
                value = "https://" + value
            result = fetch_url(value, fetcher)
        elif looks_like_html(value):
            result = read_html(value)  # the user pasted the page's HTML: read like an .html file
        else:
            result = from_text(value)
    clean = result.text.strip()
    if len(clean) < MIN_CHARS:
        raise AppError(422, "too_little_text",
                       f"Only {len(clean)} characters found. Paste the full posting (at least {MIN_CHARS}).")
    if len(clean) > MAX_CHARS:
        clean, result.truncated = clean[:MAX_CHARS], True
    result.text = clean
    log_event("intake.read", source_kind=result.kind, text_chars=len(clean), truncated=result.truncated)
    return result


# ------------------------------------------------------------------ fix the guessed labels
def relabel_private(session: Session, user: User, posting_id: int, title: str | None, company: str | None):
    """Let the owner correct the title/company the intake guessed, then rescore (the title counts in fit).
    Only the owner's private postings: anything else is a 404, so ids of others are never confirmed."""
    from backend.app.services.jobs import posting_view, profile_hash, profile_view, score_one, visible_postings

    posting = session.get(Posting, posting_id)
    if posting is None or posting.scope != "private" or posting.owner_user_id != user.id:
        raise AppError(404, "not_found", "Job not found.")
    if title is not None:
        posting.title = title.strip()[:300] or posting.title
    if company is not None:
        posting.company = company.strip()[:300] or posting.company
    session.flush()
    context = [posting_view(p) for p in session.scalars(visible_postings(session, user)).all()]
    result = score_one(session, user, posting, context)
    phash = profile_hash(profile_view(session, user))
    match = session.scalar(select(Match).where(Match.user_id == user.id, Match.posting_id == posting.id))
    if match is None:
        session.add(Match(user_id=user.id, posting_id=posting.id, result=result.model_dump(mode="json"),
                          scorer_version=result.scorer_version, profile_hash=phash))
    else:
        match.result, match.scorer_version, match.profile_hash = (result.model_dump(mode="json"),
                                                                  result.scorer_version, phash)
    session.commit()
    return posting, result
