"""Lever public Postings API: GET https://api.lever.co/v0/postings/{company}?mode=json"""

from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from ingest.contracts import RawPosting
from ingest.normalize import is_canadian
from ingest.sources.http import polite_get_json

API = "https://api.lever.co/v0/postings/{company}"


def _lever_text(job: dict) -> str:
    """Lever splits the body: descriptionPlain + lists[{text, content(html)}] + additionalPlain."""
    parts = [job.get("descriptionPlain") or ""]
    for block in job.get("lists", []):
        parts.append(f"<h3>{block.get('text', '')}</h3>{block.get('content', '')}")
    parts.append(job.get("additionalPlain") or "")
    return "\n".join(p for p in parts if p)


class LeverSource:
    """One Lever company site. Only Canadian (or remote-in-Canada) postings are yielded, unless `canada_only` is
    False (the cross-profession dataset, scripts/fetch_diverse.py, keeps every location)."""

    def __init__(self, company: str, display_name: str | None = None, get_json: Callable = polite_get_json,
                 on_payload: Callable[[object], None] | None = None, canada_only: bool = True):
        self.company = company
        self.display_name = display_name or company
        self.name = f"lever:{company}"
        self.get_json = get_json
        self.on_payload = on_payload  # e.g. archive.saver: keeps the raw payload for rebuilds
        self.canada_only = canada_only
        self.skipped_non_canada = 0

    def fetch(self) -> Iterable[RawPosting]:
        data = self.get_json(API.format(company=self.company), {"mode": "json"})
        if self.on_payload:
            self.on_payload(data)
        out = []
        for job in data:
            cats = job.get("categories") or {}
            locations = cats.get("allLocations") or [cats.get("location")]
            location = ", ".join(x for x in locations if x) or None
            body = _lever_text(job)
            if self.canada_only and not is_canadian(location, body):
                self.skipped_non_canada += 1
                continue
            created = job.get("createdAt")
            workplace = job.get("workplaceType")  # onsite | hybrid | remote | unspecified
            raw = {"company": self.company, "id": job["id"]}
            if workplace in ("onsite", "hybrid", "remote"):
                raw["work_mode"] = workplace
            out.append(RawPosting(
                source="lever", source_id=f"{self.company}:{job['id']}", url=job.get("hostedUrl"),
                title=job.get("text", "").strip(), company=self.display_name, location_text=location,
                description_html=body,
                published_at=datetime.fromtimestamp(created / 1000, tz=UTC) if created else None, raw=raw))
        return out

    def health(self) -> dict:
        try:
            data = self.get_json(API.format(company=self.company), {"mode": "json", "limit": 1})
            return {"source": self.name, "ok": True, "jobs": len(data)}
        except Exception as e:  # noqa: BLE001
            return {"source": self.name, "ok": False, "error": str(e)[:200]}
