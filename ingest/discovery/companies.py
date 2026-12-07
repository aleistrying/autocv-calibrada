"""Who might hire for this role here? Employer proposals from the local model, the web search and the catalog,
merged into one list.

Each proposal is a `Company` with the sources that named it ("llm", "search", "catalog"). Two proposals are
the same employer when their names match after dropping case, accents, punctuation and legal suffixes, or when
they share a web domain.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ingest.discovery import ats, search
from ingest.discovery.pages import LLM

COMPANIES_PROMPT = """List up to {n} real employers that hire a "{role}" in or near {area}, Canada.
First decide which kinds of employers really hire this role (for a software role: tech companies and startups,
banks, retailers; for a nurse: hospitals, clinics, home care, long-term care; for a psychometrist: private
psychology practices, hospitals, rehabilitation clinics, school boards; for a policy analyst: federal departments,
provincial ministries, agencies, associations). Then name employers of those kinds.
Prefer employers based in or with a large office in {area}. Mix large, mid-sized and small employers (not only
the best-known names). Only name organisations you are confident exist.
Answer with JSON only:
{{"companies": [{{"name": "<employer name>", "website": "<their main domain, e.g. example.ca, or empty>",
"type": "<what kind of employer it is>"}}]}}
"""


@dataclass
class Company:
    name: str
    domain: str | None = None
    kind: str = ""  # the model's employer type, when it gave one
    sources: set[str] = field(default_factory=set)
    ats_hint: tuple[str, str] | None = None  # (kind, slug) when a search result was an ATS link

    def to_dict(self) -> dict:
        return {"name": self.name, "domain": self.domain, "kind": self.kind, "sources": sorted(self.sources),
                "ats_hint": list(self.ats_hint) if self.ats_hint else None}


_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|corp|corporation|co|company|the|ltee|ltée)\b")


def name_key(name: str) -> str:
    """"The Hospital for Sick Children, Inc." -> "hospital for sick children"."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text.replace("&", " and "))
    return " ".join(_SUFFIX.sub(" ", text).split())


def clean_domain(value: str | None) -> str | None:
    """"https://www.uhn.ca/careers" -> "uhn.ca"; anything that is not a plausible domain -> None."""
    if not value:
        return None
    value = value.strip().lower()
    value = re.sub(r"^[a-z]+://", "", value).split("/")[0].removeprefix("www.")
    return value if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", value) else None


def same_site(domain: str, final_url: str, name: str) -> bool:
    """Did a request to `domain` land on the employer's own site? A model's guessed domain can redirect somewhere
    unrelated (a guessed bank domain landed on a medical-device company). True when the final host contains the
    domain's first label or a word of the employer's name (4+ letters)."""
    host = (urlsplit(final_url).hostname or "").lower()
    label = domain.lower().removeprefix("www.").split(".")[0]
    words = [w for w in name_key(name).split() if len(w) >= 4]
    return label in host or any(w in host for w in words)


def from_llm(llm: LLM, role: str, area: str, n: int = 15) -> list[Company]:
    """Employers the local model names. A reply that is not the expected JSON gives []."""
    try:
        data = json.loads(llm(COMPANIES_PROMPT.format(n=n, role=role, area=area)))
    except ValueError:
        return []
    items = data.get("companies") if isinstance(data, dict) else data
    out = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and str(item.get("name") or "").strip():
            out.append(Company(str(item["name"]).strip()[:120], clean_domain(item.get("website")),
                               str(item.get("type") or "")[:40], {"llm"}))
    return out[:n]


def _title_name(title: str, domain: str) -> str:
    """An employer name from a result title: the part after the last " - " or " | " when there is one
    ("Psychometrist - Toronto Brain Health" -> "Toronto Brain Health"), else the domain."""
    parts = [p.strip() for p in re.split(r"\s[-|–—]\s", title) if p.strip()]
    if len(parts) >= 2 and 2 <= len(parts[-1]) <= 60 and not re.search(r"\bjobs?\b|careers?", parts[-1], re.I):
        return parts[-1]
    return domain


def from_search(results: list[search.Result]) -> list[Company]:
    """Employers behind search results: an ATS link names its board; any other non-aggregator site is an
    employer site (job boards, staffing agencies and social sites are left out)."""
    out = []
    for r in results:
        if search.host_in(r.url, search.AGGREGATOR_HOSTS):
            continue
        hits = [h for h in ats.detect(r.url) if h[1]]
        if hits:
            kind, slug = hits[0]
            out.append(Company(slug, None, "", {"search"}, ats_hint=(kind, slug)))
            continue
        domain = search.host_of(r.url)
        if domain:
            out.append(Company(_title_name(r.title, domain), domain, "", {"search"}))
    return out


def merge(*groups: list[Company]) -> list[Company]:
    """One Company per employer, in first-seen order; sources, domain and ATS hints are combined."""
    merged: list[Company] = []
    by_name: dict[str, Company] = {}
    by_domain: dict[str, Company] = {}
    for group in groups:
        for c in group:
            key = name_key(c.name)
            same = by_name.get(key) or (by_domain.get(c.domain) if c.domain else None)
            if same is None:
                same = Company(c.name, c.domain, c.kind, set(c.sources), c.ats_hint)
                merged.append(same)
            else:
                same.sources |= c.sources
                same.domain = same.domain or c.domain
                same.kind = same.kind or c.kind
                same.ats_hint = same.ats_hint or c.ats_hint
            if key:
                by_name.setdefault(key, same)
            if same.domain:
                by_domain.setdefault(same.domain, same)
    return merged
