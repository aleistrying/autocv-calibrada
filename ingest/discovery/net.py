"""Polite, SSRF-safe web access for the discovery experiment.

`Web.get(url)` is the only way discovery touches the network. For every request (and every redirect hop):

- https only, port 443, no user:password in the link (a redirect to plain http is retried as https);
- the host is resolved once; if ANY address is not public (private, loopback, link-local such as the cloud
  metadata address, carrier NAT, multicast, reserved) the request is refused; the request is then sent to that
  checked address, with the name in the Host header and TLS SNI, so a DNS-rebinding answer can't swap it. The
  address check is the one Check a job's link intake uses (`backend.app.services.intake`);
- robots.txt is read once per host, BEFORE any other request to it, and obeyed for our agent name (RFC 9309: a
  4xx robots.txt allows all, a 5xx, 429 or unreachable one disallows all); its Crawl-delay, when longer than our
  interval, is used (a delay over 30 s means we skip the host);
- at most one request per second per host (a search engine gets a slower interval), a timeout and a size cap;
- HTTP 429 (or a search engine's "anomaly" page) blocks that host for the rest of the run: no retry;
- a bot check or captcha page (`bot_check`) is recorded and the host is skipped for the rest of the run: we never
  try to get past one.

`Web.subresource` is the same checks without the per-host wait, for the scripts and data calls a headless page
load makes (`headless.py`): the page load itself is the one rate-limited request.

The transport is injectable, so tests use a dict of fake pages and never touch the network.
"""

from __future__ import annotations

import json
import re
import time
import urllib.robotparser
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit

import httpx

from backend.app.services.intake import _pick_address, _public_ip  # same address rules as link intake

USER_AGENT = "AutoCV-Calibrada-discovery/0.1 (student research project; obeys robots.txt)"
ROBOTS_AGENT = "AutoCV-Calibrada-discovery"
TIMEOUT_S = 10.0
MAX_PAGE_BYTES = 2 * 1024 * 1024  # an HTML page
MAX_JSON_BYTES = 12 * 1024 * 1024  # a whole ATS board with descriptions (Greenhouse content=true) is larger
MAX_REDIRECTS = 4
MIN_INTERVAL_S = 1.0
MAX_CRAWL_DELAY_S = 30.0  # a robots.txt Crawl-delay above this: the host is skipped, not crawled slowly
REDIRECTS = (301, 302, 303, 307, 308)

# Pages that are a bot check or a captcha, not content. Matched on the start of the body (any status). We record
# them and skip the host; solving or evading them is out of scope.
_BOT_CHECK = re.compile(
    r"captcha-delivery\.com|px-captcha|g-recaptcha|h-captcha|hcaptcha\.com/1/api|cf-chl-|"
    r"<title>\s*(just a moment|attention required|security check|access denied|pardon our interruption|"
    r"are you a robot|robot check|request rejected)|_incapsula_resource|verify (that )?you are (a )?human|"
    r"checking your browser|unusual traffic from your|automated (access|requests|queries)", re.I)


def _host(url: str) -> str:
    """The URL's host as the run keys it: lower case, no trailing dot ("Example.COM." -> "example.com")."""
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def bot_check(status: int, body: bytes) -> str | None:
    """A short reason when the page is a bot check or captcha ("captcha", "challenge", ...), else None. Only the
    first 64 KiB is looked at; a normal page that merely loads reCAPTCHA for its contact form is not a bot check
    unless it also says little else (fewer than 1,500 visible characters)."""
    head = body[:65536].decode("utf-8", errors="replace")
    m = _BOT_CHECK.search(head)
    if not m:
        return None
    if status == 200 and m.group(0).lower() in ("g-recaptcha", "h-captcha"):
        visible = re.sub(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", head, flags=re.S | re.I)
        if len(" ".join(visible.split())) >= 1500:
            return None
    return " ".join(m.group(0).lower().replace("<title>", "").split())[:40]


@dataclass
class Response:
    """One HTTP answer, headers lower-cased; `body` is at most the cap plus one chunk."""

    status: int
    headers: dict[str, str]
    body: bytes


class Transport(Protocol):
    def resolve(self, host: str) -> list[str]: ...

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> Response: ...

    # optional: POST (the Workday JSON endpoint, a rendered page's data calls); transports without it can't POST
    # def post(self, url, ip, body: bytes, content_type: str, max_bytes, timeout) -> Response


class PinnedTransport:
    """The real network: GET one URL from an already-checked address, no redirects followed, no proxies."""

    def resolve(self, host: str) -> list[str]:
        import socket

        try:
            return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
        except (socket.gaierror, UnicodeError):
            return []

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> Response:
        return self._send("GET", url, ip, max_bytes, timeout)

    def post(self, url: str, ip: str, body: bytes, content_type: str, max_bytes: int, timeout: float) -> Response:
        return self._send("POST", url, ip, max_bytes, timeout, body, content_type)

    def _send(self, method: str, url: str, ip: str, max_bytes: int, timeout: float, body: bytes | None = None,
              content_type: str | None = None) -> Response:
        parts = urlsplit(url)
        host = parts.hostname or ""
        pinned = urlunsplit(("https", f"[{ip}]" if ":" in ip else ip, parts.path or "/", parts.query, ""))
        headers = {"Host": host, "User-Agent": USER_AGENT, "Accept-Language": "en-CA,en;q=0.8",
                   "Accept": "text/html,application/json,application/xhtml+xml,text/plain;q=0.8"}
        if content_type:
            headers["Content-Type"] = content_type
        deadline = time.monotonic() + timeout
        with httpx.Client(follow_redirects=False, timeout=timeout, trust_env=False) as client:
            with client.stream(method, pinned, headers=headers, content=body,
                               extensions={"sni_hostname": host}) as resp:
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes or time.monotonic() >= deadline:
                        break
                return Response(resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, bytes(body))


@dataclass
class Page:
    """A fetched page: the final URL after redirects, the status and the body."""

    url: str
    status: int
    content_type: str
    body: bytes
    rendered: bool = False  # True when the body is the DOM after headless Chromium ran the page's scripts

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.body)


class FetchError(Exception):
    """A request that did not give a usable answer (adapters' get_json raises it, like raise_for_status)."""


@dataclass
class Web:
    """Every discovery request goes through here. Counters say what the run cost."""

    transport: Transport = field(default_factory=PinnedTransport)
    min_interval: float = MIN_INTERVAL_S
    host_intervals: dict[str, float] = field(default_factory=lambda: {"html.duckduckgo.com": 6.0})
    max_requests: int = 5000  # a hard stop for one run
    clock: object = time.monotonic
    sleep: object = time.sleep
    requests: Counter = field(default_factory=Counter)  # host -> requests sent (robots.txt included)
    refused: Counter = field(default_factory=Counter)  # reason -> requests not sent (or answered 429)
    refused_hosts: Counter = field(default_factory=Counter)  # "reason host" -> count, to see who refused what
    blocked: set = field(default_factory=set)  # hosts that answered 429 or a bot check: nothing more is sent
    bot_checks: dict = field(default_factory=dict)  # host -> what the bot check / captcha page said
    robots_state: dict = field(default_factory=dict)  # host -> "ok" | "missing" (4xx) | "unreachable" | "429"
    subrequests: Counter = field(default_factory=Counter)  # host -> a headless page's scripts/data calls sent
    _robots: dict = field(default_factory=dict)
    _last: dict = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.requests.values())

    def block(self, host: str) -> None:
        self.blocked.add(host)

    def _refuse(self, reason: str, url: str) -> None:
        self.refused[reason] += 1
        self.refused_hosts[f"{reason} {(urlsplit(url).hostname or '?').lower()}"] += 1

    # ------------------------------------------------------------------ checks
    def _check(self, url: str) -> tuple[str, str] | str:
        """(host, pinned ip) when the URL may be fetched, else the refusal reason."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return "bad_url"
        host = _host(url)
        if parts.scheme != "https" or not host:
            return "not_https"
        if parts.username or parts.password or (port is not None and port != 443):
            return "not_allowed"
        if host in self.blocked:
            return "host_blocked_bot_check" if host in self.bot_checks else "host_blocked_429"
        addresses = self.transport.resolve(host)
        if not addresses:
            return "dns_failed"
        if not all(_public_ip(a) for a in addresses):
            return "private_address"
        return host, _pick_address(addresses)

    def _wait(self, host: str) -> None:
        interval = self.host_intervals.get(host, self.min_interval)
        last = self._last.get(host)
        if last is not None:
            gap = interval - (self.clock() - last)
            if gap > 0:
                self.sleep(gap)
        self._last[host] = self.clock()

    def _send(self, url: str, host: str, ip: str, max_bytes: int, post: tuple[bytes, str] | None = None,
              wait: bool = True) -> Response | None:
        if self.total >= self.max_requests:
            self.refused["budget"] += 1
            return None
        if wait:
            self._wait(host)
            self.requests[host] += 1
        else:
            self.subrequests[host] += 1
        try:
            if post is not None:
                return self.transport.post(url, ip, post[0], post[1], max_bytes, TIMEOUT_S)
            return self.transport.get(url, ip, max_bytes, TIMEOUT_S)
        except Exception:  # noqa: BLE001 - timeouts, TLS and connection errors all mean "no answer"
            self.refused["network_error"] += 1
            return None

    def record_bot_check(self, host: str, reason: str) -> None:
        """A bot check or captcha: remember what it said and send nothing more to that host in this run."""
        self.bot_checks.setdefault(host, reason)
        self.block(host)

    def allowed_by_robots(self, url: str) -> bool:
        """Read the host's robots.txt (once, before anything else is sent to the host) and apply it to `url`."""
        host = _host(url)  # one cache entry per host: "Example.com." and "example.com" share one robots.txt
        if host not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            checked = self._check(f"https://{host}/robots.txt")
            res = None if isinstance(checked, str) else self._send(f"https://{host}/robots.txt", *checked, 512_000)
            if res is not None and res.status == 429:
                self.block(host)
            if res is None or res.status >= 500 or res.status == 429:
                parser.disallow_all = True
                self.robots_state[host] = "429" if res is not None and res.status == 429 else "unreachable"
            elif res.status >= 400:
                parser.allow_all = True
                self.robots_state[host] = "missing"
            else:
                parser.parse(res.body.decode("utf-8", errors="replace").splitlines())
                self.robots_state[host] = "ok"
                delay = parser.crawl_delay(ROBOTS_AGENT)
                if delay is not None and float(delay) > MAX_CRAWL_DELAY_S:
                    parser.disallow_all = True
                    self.robots_state[host] = "crawl_delay_too_long"
                elif delay is not None and float(delay) > self.host_intervals.get(host, self.min_interval):
                    self.host_intervals[host] = float(delay)
            self._robots[host] = parser
        return self._robots[host].can_fetch(ROBOTS_AGENT, url)

    def _robots_refusal(self, url: str) -> str:
        """"robots_txt" when the file says no; "robots_unreachable" when it could not be read (so all is no)."""
        state = self.robots_state.get(_host(url), "ok")
        return "robots_txt" if state in ("ok", "crawl_delay_too_long") else "robots_unreachable"

    # ------------------------------------------------------------------ public
    def get(self, url: str, params: dict | None = None, max_bytes: int = MAX_PAGE_BYTES) -> Page | None:
        """GET a page (following up to MAX_REDIRECTS redirects, each one checked again), or None when it was
        refused or did not answer; the reason is counted in `refused`. Non-200 answers are returned as pages."""
        if params:
            url = f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"
        for _hop in range(MAX_REDIRECTS + 1):
            checked = self._check(url)
            if isinstance(checked, str):
                self._refuse(checked, url)
                return None
            host, ip = checked
            if not self.allowed_by_robots(url):
                self._refuse(self._robots_refusal(url), url)
                return None
            if host in self.blocked:
                self._refuse("host_blocked_429", url)
                return None
            res = self._send(url, host, ip, max_bytes)
            if res is None:
                return None
            if res.status == 429:
                self.block(host)
                self._refuse("http_429", url)
                return None
            reason = bot_check(res.status, res.body)
            if reason:
                self.record_bot_check(host, reason)
                self._refuse("bot_check", url)
                return None
            if res.status in REDIRECTS and res.headers.get("location"):
                url = urljoin(url, res.headers["location"])
                if url.startswith("http://"):  # many sites still redirect to plain http: ask for https instead
                    url = "https://" + url[len("http://"):]
                continue
            if len(res.body) > max_bytes:
                self._refuse("too_large", url)
                return None
            return Page(url, res.status, res.headers.get("content-type", ""), res.body)
        self._refuse("too_many_redirects", url)
        return None

    def get_json(self, url: str, params: dict | None = None):
        """For the ingest adapters (their `get_json`): the parsed JSON, or FetchError like raise_for_status."""
        page = self.get(url, params, max_bytes=MAX_JSON_BYTES)
        if page is None:
            raise FetchError("refused or no answer")
        if page.status != 200:
            raise FetchError(f"HTTP {page.status}")
        try:
            return page.json()
        except ValueError as e:
            raise FetchError("not JSON") from e

    def post_json(self, url: str, payload: dict, max_bytes: int = MAX_JSON_BYTES):
        """POST a JSON body and parse the JSON answer (the Workday job-list endpoint). Same checks as `get`
        (robots.txt first, private addresses, the per-host wait, 429, bot checks); a redirect is not followed.
        Raises FetchError when there is no usable answer."""
        checked = self._check(url)
        if isinstance(checked, str):
            self._refuse(checked, url)
            raise FetchError(checked)
        host, ip = checked
        if not self.allowed_by_robots(url):
            self._refuse(self._robots_refusal(url), url)
            raise FetchError("robots.txt")
        if host in self.blocked:
            self._refuse("host_blocked_429", url)
            raise FetchError("blocked")
        if not hasattr(self.transport, "post"):
            raise FetchError("this transport cannot POST")
        res = self._send(url, host, ip, max_bytes, post=(json.dumps(payload).encode(), "application/json"))
        if res is None:
            raise FetchError("no answer")
        if res.status == 429:
            self.block(host)
            self._refuse("http_429", url)
            raise FetchError("HTTP 429")
        if bot_check(res.status, res.body):
            self.record_bot_check(host, bot_check(res.status, res.body))
            self._refuse("bot_check", url)
            raise FetchError("bot check")
        if res.status != 200 or len(res.body) > max_bytes:
            raise FetchError(f"HTTP {res.status}")
        try:
            return json.loads(res.body)
        except ValueError as e:
            raise FetchError("not JSON") from e

    def subresource(self, url: str, method: str = "GET", body: bytes | None = None, content_type: str = "",
                    max_bytes: int = MAX_PAGE_BYTES) -> Response | None:
        """One script or data call made by a page in headless Chromium: https only, the private-address check,
        robots.txt (read first if this host is new), blocked hosts, the size cap; GET or POST only, and no
        redirect followed here (the browser asks again for the new address, which is checked again). Not
        rate-limited per request: the page load it belongs to was. None means "do not load it"."""
        checked = self._check(url)
        if isinstance(checked, str):
            self._refuse(f"sub_{checked}", url)
            return None
        host, ip = checked
        if method not in ("GET", "POST") or (method == "POST" and not hasattr(self.transport, "post")):
            self._refuse("sub_method", url)
            return None
        if not self.allowed_by_robots(url):
            self._refuse(f"sub_{self._robots_refusal(url)}", url)
            return None
        if host in self.blocked:
            self._refuse("sub_host_blocked", url)
            return None
        res = self._send(url, host, ip, max_bytes, post=(body or b"", content_type) if method == "POST" else None,
                         wait=False)
        if res is None:
            return None
        if res.status == 429:
            self.block(host)
            self._refuse("sub_http_429", url)
            return None
        if len(res.body) > max_bytes:
            self._refuse("sub_too_large", url)
            return None
        return res
