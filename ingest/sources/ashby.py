"""Ashby public Job Posting API: GET https://api.ashbyhq.com/posting-api/job-board/{org}

The API is public and documented by Ashby for companies that build their own careers page: no key, one request per
board, full description HTML included. Unlisted jobs (`isListed: false`) are skipped.
"""

from collections.abc import Callable, Iterable
from datetime import datetime

from ingest.contracts import RawPosting
from ingest.normalize import html_to_text, is_canadian
from ingest.sources.http import polite_get_json

API = "https://api.ashbyhq.com/posting-api/job-board/{org}"
WORK_MODES = {"onsite": "onsite", "hybrid": "hybrid", "remote": "remote"}


def ashby_location(job: dict) -> str | None:
    """All of a job's places in one string: "Toronto, Ontario, Canada; London, United Kingdom".

    Ashby gives a primary `location` (a free label) with a structured `address`, plus `secondaryLocations`. Joining
    them lets the normal Canada filter see "Canada" next to a bare "Toronto" or "Remote".
    """
    places = [{"location": job.get("location"), "address": job.get("address")}] + list(
        job.get("secondaryLocations") or [])
    parts = []
    for place in places:
        address = ((place.get("address") or {}).get("postalAddress") or {})
        bits = [place.get("location"), address.get("addressLocality"), address.get("addressRegion"),
                address.get("addressCountry")]
        seen: list[str] = []
        for bit in bits:
            bit = (bit or "").strip()
            if bit and bit.lower() not in (s.lower() for s in seen):
                seen.append(bit)
        if seen:
            parts.append(", ".join(seen))
    return "; ".join(parts) or None


class AshbySource:
    """One Ashby job board. Only Canadian (or remote-in-Canada) postings are yielded, unless `canada_only` is
    False."""

    def __init__(self, org: str, company: str | None = None, get_json: Callable = polite_get_json,
                 on_payload: Callable[[object], None] | None = None, canada_only: bool = True):
        self.org = org
        self.company = company or org
        self.name = f"ashby:{org}"
        self.get_json = get_json  # injectable for tests (recorded JSON, no network)
        self.on_payload = on_payload  # e.g. archive.saver: keeps the raw payload for rebuilds
        self.canada_only = canada_only
        self.skipped_non_canada = 0

    def fetch(self) -> Iterable[RawPosting]:
        data = self.get_json(API.format(org=self.org), {"includeCompensation": "true"})
        if self.on_payload:
            self.on_payload(data)
        out = []
        for job in data.get("jobs", []):
            if job.get("isListed") is False:
                continue
            location = ashby_location(job)
            content = job.get("descriptionHtml") or ""
            if self.canada_only and not is_canadian(location, job.get("descriptionPlain") or html_to_text(content)):
                self.skipped_non_canada += 1
                continue
            raw = {"board": self.org, "id": job["id"]}
            mode = WORK_MODES.get((job.get("workplaceType") or "").lower())
            if mode:
                raw["work_mode"] = mode
            published = job.get("publishedAt")
            out.append(RawPosting(
                source="ashby", source_id=f"{self.org}:{job['id']}", url=job.get("jobUrl"),
                title=(job.get("title") or "").strip(), company=self.company, location_text=location,
                description_html=content,
                published_at=datetime.fromisoformat(published) if published else None, raw=raw))
        return out

    def health(self) -> dict:
        try:
            data = self.get_json(API.format(org=self.org), None)
            return {"source": self.name, "ok": True, "jobs": len(data.get("jobs", []))}
        except Exception as e:  # noqa: BLE001 - health must report, not raise
            return {"source": self.name, "ok": False, "error": str(e)[:200]}
