"""Free web search: DuckDuckGo's HTML results page (no key, robots.txt allows it), read politely.

One GET per query, at most one every 6 seconds (`net.Web.host_intervals`). Result links come wrapped in a
`duckduckgo.com/l/?uddg=<real url>` redirect; the real URL is taken from the parameter, so the redirect is
never followed. Ads (links to `duckduckgo.com/y.js`) are dropped. If the engine answers 429 or with its
"anomaly" (bot check) page, search stops for the rest of the run: we never try to get past a bot check.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from ingest.discovery.net import Web

ENGINE = "https://html.duckduckgo.com/html/"
ENGINE_HOST = "html.duckduckgo.com"
# Never followed (the brief: no LinkedIn, Indeed or Glassdoor) and never proposed as an employer.
SKIP_HOSTS = ("linkedin.com", "lnkd.in", "indeed.com", "indeed.ca", "glassdoor.com", "glassdoor.ca")
# Job aggregators and directories: followed by the click path (they are pages, not employers) but not
# proposed as companies.
AGGREGATOR_HOSTS = SKIP_HOSTS + (
    "workopolis.com", "jobbank.gc.ca", "ziprecruiter.com", "ziprecruiter.ca", "simplyhired.ca", "simplyhired.com",
    "monster.ca", "monster.com", "talent.com", "eluta.ca", "jooble.org", "careerjet.ca", "jobrapido.com",
    "broxer.com", "neuvoo.ca", "workingincanada.gc.ca", "careerbeacon.com", "jobillico.com", "wowjobs.ca",
    "salary.com", "payscale.com", "glassdoor.co.uk", "builtin.com", "wellfound.com", "dice.com", "jobboom.com",
    "youtube.com", "facebook.com", "reddit.com", "wikipedia.org", "instagram.com", "x.com", "twitter.com",
    "tiktok.com", "quora.com", "roberthalf.com", "roberthalf.ca", "randstad.ca", "adecco.ca", "hays.ca",
    "kforce.com", "aerotek.com", "teksystems.com", "jobs.ca", "careerbuilder.com", "snagajob.com",
    "learn4good.com", "jobisjob.ca", "trovit.ca", "zippia.com", "careeronestop.org", "bls.gov",
    "canada.ca", "ontario.ca", "ca.trabajo.org", "grabjobs.co", "allstarjobs.ca", "jobboardfinder.com",
    "careers.indeed.com", "linkedin.ca", "ca.linkedin.com", "www.linkedin.com",
)


@dataclass
class Result:
    url: str
    title: str
    snippet: str = ""


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def host_in(url: str, hosts: tuple[str, ...]) -> bool:
    """True when the URL's host is one of `hosts` or a subdomain of one."""
    host = host_of(url)
    return any(host == h or host.endswith("." + h) for h in hosts)


class _ResultParser(HTMLParser):
    """Collects (href, title text, snippet) of DuckDuckGo's `result__a` / `result__snippet` elements."""

    def __init__(self):
        super().__init__()
        self.results: list[list[str]] = []
        self._in: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "a" and "result__a" in cls.split():
            self.results.append([a.get("href") or "", "", ""])
            self._in = "title"
        elif "result__snippet" in cls.split() and self.results:
            self._in = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "td", "div"):
            self._in = None

    def handle_data(self, data):
        if self._in == "title":
            self.results[-1][1] += data
        elif self._in == "snippet":
            self.results[-1][2] += data


def real_url(href: str) -> str | None:
    """The target of a result link: the `uddg` parameter of a DuckDuckGo redirect, or the link itself. Ads and
    any other DuckDuckGo-internal link give None."""
    href = html.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    parts = urlsplit(href)
    if (parts.hostname or "").endswith("duckduckgo.com"):
        target = (parse_qs(parts.query).get("uddg") or [""])[0]
        if not target or host_of(target).endswith("duckduckgo.com"):
            return None  # an ad (y.js) or an internal link
        return target
    return href if parts.scheme in ("http", "https") else None


def parse_results(page_html: str) -> list[Result]:
    parser = _ResultParser()
    parser.feed(page_html)
    out, seen = [], set()
    for href, title, snippet in parser.results:
        url = real_url(href)
        if url and url not in seen:
            seen.add(url)
            out.append(Result(url, " ".join(title.split()), " ".join(snippet.split())))
    return out


def search(web: Web, query: str, limit: int = 10) -> list[Result]:
    """Up to `limit` organic results for the query (Canada region), or [] when search is unavailable."""
    page = web.get(ENGINE, {"q": query, "kl": "ca-en"})
    if page is None:
        return []
    low = page.text.lower()
    if page.status != 200 or "anomaly-modal" in low or "challenge-form" in low:
        web.block(ENGINE_HOST)  # a bot check: stop searching for this run, never try to get past it
        web.refused["search_bot_check"] += 1
        return []
    return parse_results(page.text)[:limit]
