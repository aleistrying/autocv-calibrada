"""Headless Chromium as a FALLBACK fetcher, for careers pages that only show their jobs after JavaScript runs.

It is used in two cases only (`run.Fetcher`): the plain fetch gave a page with no usable content (`looks_empty`: a
JavaScript shell with almost no text, no job links and no structured data), or the host is an applicant-tracking
system known to build its pages with JavaScript (`needs_js`: Workday, Taleo, SuccessFactors, njoyn, iCIMS,
Oracle Recruiting Cloud).

The browser itself never touches the network. Chromium is started with a proxy that does not exist, and every
request the page makes is intercepted:

- the page itself is fetched first by `net.Web.get` (robots.txt read first, the private-address check on the link
  and on every redirect, the 1 request/second per host wait, 429 and bot-check stops, the size cap) and handed to
  the browser as the document: a page load is ONE rate-limited request;
- the page's scripts and data calls (`script`, `xhr`, `fetch`, frames) are allowed only from the same site (the
  same host on a platform many employers share, such as myworkdayjobs.com) or a known script CDN; they are
  fetched by `net.Web.subresource` (the same checks, robots.txt included, without the per-request wait) and
  capped per page in number, bytes and time; images, fonts, styles and media are not loaded; WebSockets are
  closed; the page may not navigate itself elsewhere;
- the browser sends the same honest User-Agent as every other discovery request.

No stealth plugin, no fingerprint changes, no captcha solving, no login: when the rendered page is a bot check
(`net.bot_check`) it is recorded and the host is skipped for the rest of the run.

`Browser` is an interface: the tests pass a fake that "renders" fixed HTML, so CI needs no browser or network.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from ingest.discovery import pages
from ingest.discovery.net import USER_AGENT, Page, Response, Web, bot_check

# hosts of applicant-tracking systems that build their job pages with JavaScript
JS_HOSTS = re.compile(r"(^|\.)(myworkdayjobs\.com|taleo\.net|successfactors\.(com|eu)|jobs\.sap\.com|njoyn\.com|"
                      r"icims\.com|oraclecloud\.com)$", re.I)
# script CDNs a careers page may load its code from (besides its own site)
CDN_HOSTS = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com", "ajax.googleapis.com", "code.jquery.com",
             "stackpath.bootstrapcdn.com", "maxcdn.bootstrapcdn.com", "myworkdaycdn.com", "rmkcdn.successfactors.com",
             "static.oracle.com")
# platforms whose domain is shared by many employers: there, "same site" means the same host
SHARED_PLATFORMS = {"myworkdayjobs.com", "taleo.net", "successfactors.com", "successfactors.eu", "njoyn.com",
                    "icims.com", "oraclecloud.com", "smartrecruiters.com", "greenhouse.io", "lever.co", "ashbyhq.com"}
RESOURCE_TYPES = {"script", "xhr", "fetch", "document"}  # "document" here is a frame inside the page
MAX_SUBRESOURCES = 120  # per page (a single-page app loads its code in many small modules)
MAX_SUBRESOURCE_BYTES = 6 * 1024 * 1024  # one script bundle can be larger than an HTML page
MAX_PAGE_BYTES_TOTAL = 16 * 1024 * 1024  # all of a page's scripts and data calls together
RENDER_TIMEOUT_S = 25.0
SETTLE_S = 6.0  # after the page's own "load", how long to wait for its data calls to finish
# second-level labels under which the registrable domain is three labels long (uhn.on.ca, canada.gc.ca, x.co.uk)
_SECOND_LEVEL = {"on", "gc", "qc", "bc", "ab", "mb", "sk", "ns", "nb", "nl", "pe", "yk", "nt", "nu", "co", "com",
                 "org", "gov", "ac", "edu", "net"}
_NEEDS_JS_TEXT = re.compile(r"(enable|turn on|requires?) javascript|javascript (is )?(required|disabled)|"
                            r"you need to enable javascript", re.I)


def site_of(host: str) -> str:
    """The registrable domain, roughly: "careers.uhn.ca" -> "uhn.ca"; "x.wd3.myworkdayjobs.com" -> "myworkdayjobs.com";
    "www.ontario.ca" -> "ontario.ca"; "jobs.on.ca" style hosts keep three labels."""
    labels = host.lower().rstrip(".").split(".")
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def needs_js(url: str) -> bool:
    """Is this a host of an applicant-tracking system known to need JavaScript?"""
    return bool(JS_HOSTS.search((urlsplit(url).hostname or "").lower()))


def looks_empty(page: Page) -> bool:
    """A page with no usable content: no JobPosting data, no single-job links, no ATS link, and either under 400
    characters of visible text or under 1,500 with a "please enable JavaScript" notice (a JavaScript shell)."""
    if page.status != 200:
        return False
    parsed = pages.parse(page.url, page.text)
    if pages.job_postings(parsed) or pages.job_links(parsed, 1):
        return False
    from ingest.discovery.ats import detect

    if detect(page.text):
        return False
    size = len(parsed.text)
    return size < 400 or (size < 1500 and bool(_NEEDS_JS_TEXT.search(page.text)))


@dataclass
class SubRequest:
    """One request a page makes while it runs (a script, a data call, a frame)."""

    url: str
    method: str = "GET"
    resource_type: str = "script"
    body: bytes | None = None
    content_type: str = ""


Fetch = Callable[[SubRequest], Response | None]


class Browser(Protocol):
    def render(self, url: str, html: bytes, fetch: Fetch, timeout_s: float) -> str | None:
        """Load `html` as the document at `url`, run its scripts, and return the DOM as HTML (None on failure).
        Every other request the page makes goes to `fetch`; None from `fetch` means the request is aborted."""
        ...

    def close(self) -> None: ...


@dataclass
class Headless:
    """The fallback fetcher. Counters say what it cost and what it refused."""

    web: Web
    browser: Browser
    clock: object = time.monotonic
    pages_rendered: Counter = field(default_factory=Counter)  # host -> pages rendered
    refused: Counter = field(default_factory=Counter)  # reason -> sub-requests not loaded
    failed: Counter = field(default_factory=Counter)  # host -> renders that gave nothing

    def allow(self, req: SubRequest, page_host: str) -> str | None:
        """Why this sub-request may not be loaded, or None when it may."""
        if req.resource_type not in RESOURCE_TYPES:
            return f"type_{req.resource_type}"
        host = (urlsplit(req.url).hostname or "").lower()
        if any(host == c or host.endswith("." + c) for c in CDN_HOSTS):
            return None
        if site_of(host) != site_of(page_host) or (site_of(page_host) in SHARED_PLATFORMS and host != page_host):
            return "other_site"
        return None

    def render(self, url: str, prefetched: Page | None = None) -> Page | None:
        """The page at `url` after its JavaScript ran, or None. `prefetched` is the plain fetch already made (it is
        reused: no second request). Non-200 answers are returned as they are, without rendering."""
        page = prefetched if prefetched is not None else self.web.get(url)
        if page is None or page.status != 200:
            return page
        host = (urlsplit(page.url).hostname or "").lower()
        budget = {"n": 0, "bytes": 0, "deadline": self.clock() + RENDER_TIMEOUT_S}

        def fetch(req: SubRequest) -> Response | None:
            reason = self.allow(req, host)
            if reason is None and budget["n"] >= MAX_SUBRESOURCES:
                reason = "page_budget"
            if reason is None and (budget["bytes"] >= MAX_PAGE_BYTES_TOTAL or self.clock() >= budget["deadline"]):
                reason = "page_budget"
            if reason:
                self.refused[reason] += 1
                return None
            budget["n"] += 1
            res = self.web.subresource(req.url, req.method, req.body, req.content_type, MAX_SUBRESOURCE_BYTES)
            if res is not None:
                budget["bytes"] += len(res.body)
            return res

        try:
            html = self.browser.render(page.url, page.body, fetch, RENDER_TIMEOUT_S)
        except Exception:  # noqa: BLE001 - a crashed or hung page must not stop the run
            html = None
        self.pages_rendered[host] += 1
        if not html:
            self.failed[host] += 1
            return None
        body = html.encode("utf-8", errors="replace")
        reason = bot_check(200, body)
        if reason:
            self.web.record_bot_check(host, reason)
            self.web.refused["bot_check"] += 1
            return None
        return Page(page.url, 200, "text/html", body, rendered=True)

    def close(self) -> None:
        self.browser.close()


class PlaywrightBrowser:
    """The real browser: headless Chromium through Playwright (an experiment extra, not a core requirement).

    Chromium is pointed at a proxy that does not exist (port 9 on this machine), so a request that somehow escaped
    the interception below could not reach anything. Service workers are blocked (they would bypass routing) and
    WebRTC may not use UDP outside the proxy. One browser for the run, a fresh context (no cookies kept) per page."""

    def __init__(self):
        self._pw = None
        self._browser = None

    def _start(self):
        from playwright.sync_api import sync_playwright  # imported here: tests and the app never need it

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=True, proxy={"server": "http://127.0.0.1:9"},
            args=["--force-webrtc-ip-handling-policy", "--webrtc-ip-handling-policy=disable_non_proxied_udp"])

    def render(self, url: str, html: bytes, fetch: Fetch, timeout_s: float) -> str | None:
        """DOM of `url` after its JavaScript ran, or None on a Playwright error.
        `html` (already fetched) answers the first navigation; every other request goes through `fetch`, so the
        caller's rules apply, and the browser itself has no route out (dead proxy). Redirects are not followed."""
        from playwright.sync_api import Error as PlaywrightError

        if self._browser is None:
            self._start()
        context = self._browser.new_context(user_agent=USER_AGENT, locale="en-CA", service_workers="block",
                                            accept_downloads=False)
        state = {"document_served": False}
        page = context.new_page()

        def handle(route, request):
            main_nav = request.is_navigation_request() and request.frame == page.main_frame
            if main_nav and not state["document_served"]:
                state["document_served"] = True
                route.fulfill(status=200, headers={"content-type": "text/html; charset=utf-8"}, body=html)
                return
            if main_nav:  # the page tried to send itself somewhere else: not followed
                route.abort("blockedbyclient")
                return
            res = fetch(SubRequest(request.url, request.method, request.resource_type, request.post_data_buffer,
                                   request.headers.get("content-type", "")))
            if res is None:
                route.abort("blockedbyclient")
                return
            headers = {k: v for k, v in res.headers.items()
                       if k not in ("content-encoding", "content-length", "transfer-encoding")}
            route.fulfill(status=res.status, headers=headers, body=res.body)

        context.route("**/*", handle)
        context.route_web_socket("**/*", lambda ws: ws.close())
        try:
            page.goto(url, wait_until="load", timeout=timeout_s * 1000)
            try:
                page.wait_for_load_state("networkidle", timeout=SETTLE_S * 1000)
            except PlaywrightError:
                pass  # a page that keeps polling: take the DOM as it is now
            return page.content()
        except PlaywrightError:
            return None
        finally:
            context.close()

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
            self._pw.stop()
            self._browser = self._pw = None
