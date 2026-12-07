"""Polite, SSRF-safe web access for the discovery experiment.

`Web.get(url)` is the only way discovery touches the network. For every request (and every redirect hop):

- https only, port 443, no user:password in the link (a redirect to plain http is retried as https);
- the host is resolved once; if ANY address is not public (private, loopback, link-local such as the cloud
  metadata address, carrier NAT, multicast, reserved) the request is refused; the request is then sent to that
  checked address, with the name in the Host header and TLS SNI, so a DNS-rebinding answer can't swap it. The
  address check is the one Check a job's link intake uses (`backend.app.services.intake`);
- robots.txt is read once per host and obeyed for our agent name (RFC 9309: a 4xx robots.txt allows all, a 5xx
  or unreachable one disallows all);
- at most one request per second per host (a search engine gets a slower interval), a timeout and a size cap;
- HTTP 429 (or a search engine's "anomaly" page) blocks that host for the rest of the run: no retry.

The transport is injectable, so tests use a dict of fake pages and never touch the network.
"""

from __future__ import annotations

import json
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
REDIRECTS = (301, 302, 303, 307, 308)


@dataclass
class Response:
    """One HTTP answer, headers lower-cased; `body` is at most the cap plus one chunk."""

    status: int
    headers: dict[str, str]
    body: bytes


class Transport(Protocol):
    def resolve(self, host: str) -> list[str]: ...

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> Response: ...


class PinnedTransport:
    """The real network: GET one URL from an already-checked address, no redirects followed, no proxies."""

    def resolve(self, host: str) -> list[str]:
        import socket

        try:
            return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
        except (socket.gaierror, UnicodeError):
            return []

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> Response:
        parts = urlsplit(url)
        host = parts.hostname or ""
        pinned = urlunsplit(("https", f"[{ip}]" if ":" in ip else ip, parts.path or "/", parts.query, ""))
        headers = {"Host": host, "User-Agent": USER_AGENT, "Accept-Language": "en-CA,en;q=0.8",
                   "Accept": "text/html,application/json,application/xhtml+xml,text/plain;q=0.8"}
        deadline = time.monotonic() + timeout
        with httpx.Client(follow_redirects=False, timeout=timeout, trust_env=False) as client:
            with client.stream("GET", pinned, headers=headers, extensions={"sni_hostname": host}) as resp:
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
    blocked: set = field(default_factory=set)  # hosts that answered 429: nothing more is sent to them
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
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme != "https" or not host:
            return "not_https"
        if parts.username or parts.password or (port is not None and port != 443):
            return "not_allowed"
        if host in self.blocked:
            return "host_blocked_429"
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

    def _send(self, url: str, host: str, ip: str, max_bytes: int) -> Response | None:
        if self.total >= self.max_requests:
            self.refused["budget"] += 1
            return None
        self._wait(host)
        self.requests[host] += 1
        try:
            return self.transport.get(url, ip, max_bytes, TIMEOUT_S)
        except Exception:  # noqa: BLE001 - timeouts, TLS and connection errors all mean "no answer"
            self.refused["network_error"] += 1
            return None

    def allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if host not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            checked = self._check(f"https://{host}/robots.txt")
            res = None if isinstance(checked, str) else self._send(f"https://{host}/robots.txt", *checked, 512_000)
            if res is not None and res.status == 429:
                self.block(host)
            if res is None or res.status >= 500 or res.status == 429:
                parser.disallow_all = True
            elif res.status >= 400:
                parser.allow_all = True
            else:
                parser.parse(res.body.decode("utf-8", errors="replace").splitlines())
            self._robots[host] = parser
        return self._robots[host].can_fetch(ROBOTS_AGENT, url)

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
                self._refuse("robots_txt", url)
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
