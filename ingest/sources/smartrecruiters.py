"""SmartRecruiters public Posting API (no key; documented for companies' own career sites).

    GET https://api.smartrecruiters.com/v1/companies/{company}/postings?country=ca&limit=100&offset=N   (the list)
    GET https://api.smartrecruiters.com/v1/companies/{company}/postings/{id}                          (one posting)

The list has no description, so every Canadian posting costs one more request (at 1 request/second, a board with
250 Canadian postings takes about four minutes). The list and the details are archived together as one document,
{"postings": [detail, ...]}, so a replay needs no network.
"""

from collections.abc import Callable, Iterable
from datetime import datetime

from ingest.contracts import RawPosting
from ingest.normalize import is_canadian
from ingest.sources.http import polite_get_json

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
PAGE = 100
SECTIONS = ("jobDescription", "qualifications", "additionalInformation", "companyDescription")


def sr_location(loc: dict) -> str | None:
    """"Montreal, QC, Canada" from the posting's location (fullLocation when present)."""
    if loc.get("fullLocation"):
        return loc["fullLocation"]
    parts = [loc.get("city"), loc.get("region"), "Canada" if (loc.get("country") or "").lower() == "ca"
             else loc.get("country")]
    return ", ".join(p for p in parts if p) or None


def sr_description(detail: dict) -> str:
    """The job ad's sections as HTML, role first and the company blurb last."""
    sections = ((detail.get("jobAd") or {}).get("sections") or {})
    parts = []
    for key in SECTIONS:
        sec = sections.get(key) or {}
        if sec.get("text"):
            parts.append(f"<h3>{sec.get('title') or ''}</h3>{sec['text']}")
    return "\n".join(parts)


class SmartRecruitersSource:
    """One SmartRecruiters company. The list is asked for Canada only (country=ca); each posting is then checked
    with the usual Canada filter. `max_postings` caps the detail requests for a very large board."""

    def __init__(self, company: str, display_name: str | None = None, get_json: Callable = polite_get_json,
                 on_payload: Callable[[object], None] | None = None, canada_only: bool = True,
                 max_postings: int | None = None):
        self.company = company
        self.display_name = display_name
        self.name = f"smartrecruiters:{company}"
        self.get_json = get_json
        self.on_payload = on_payload
        self.canada_only = canada_only
        self.max_postings = max_postings
        self.skipped_non_canada = 0

    def _collect(self) -> dict:
        """{"postings": [detail, ...]}: the list pages, then one detail request per posting.

        A replayed payload is already that document (archive.replay_get_json returns it for any URL)."""
        params = {"limit": PAGE, "offset": 0}
        if self.canada_only:
            params["country"] = "ca"
        first = self.get_json(API.format(company=self.company), params)
        if "postings" in first:
            return first
        items, page = list(first.get("content") or []), first
        while len(items) < (page.get("totalFound") or 0) and page.get("content"):
            if self.max_postings and len(items) >= self.max_postings:
                break
            params["offset"] = len(items)
            page = self.get_json(API.format(company=self.company), dict(params))
            items += page.get("content") or []
        items = items[:self.max_postings] if self.max_postings else items
        base = API.format(company=self.company)
        return {"postings": [self.get_json(f"{base}/{item['id']}", None) for item in items]}

    def fetch(self) -> Iterable[RawPosting]:
        data = self._collect()
        if self.on_payload:
            self.on_payload(data)
        out = []
        for job in data["postings"]:
            loc = job.get("location") or {}
            location = sr_location(loc)
            body = sr_description(job)
            if self.canada_only and not is_canadian(location, body):
                self.skipped_non_canada += 1
                continue
            raw = {"company": self.company, "id": job["id"]}
            if loc.get("remote"):
                raw["work_mode"] = "remote"
            elif loc.get("hybrid"):
                raw["work_mode"] = "hybrid"
            released = job.get("releasedDate")
            out.append(RawPosting(
                source="smartrecruiters", source_id=f"{self.company}:{job['id']}", url=job.get("postingUrl"),
                title=(job.get("name") or "").strip(),
                company=self.display_name or (job.get("company") or {}).get("name") or self.company,
                location_text=location, description_html=body,
                published_at=datetime.fromisoformat(released.replace("Z", "+00:00")) if released else None,
                raw=raw))
        return out

    def health(self) -> dict:
        try:
            data = self.get_json(API.format(company=self.company), {"limit": 1, "country": "ca"})
            return {"source": self.name, "ok": True, "jobs": data.get("totalFound", 0)}
        except Exception as e:  # noqa: BLE001 - health must report, not raise
            return {"source": self.name, "ok": False, "error": str(e)[:200]}
