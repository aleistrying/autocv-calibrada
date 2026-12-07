"""Greenhouse public Job Board API: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"""

from collections.abc import Callable, Iterable
from datetime import datetime

from ingest.contracts import RawPosting
from ingest.normalize import html_to_text, is_canadian
from ingest.sources.http import polite_get_json

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


class GreenhouseSource:
    """One Greenhouse board. Only Canadian (or remote-in-Canada) postings are yielded, unless `canada_only` is
    False (the cross-profession dataset, scripts/fetch_diverse.py, keeps every location)."""

    def __init__(self, token: str, company: str | None = None, get_json: Callable = polite_get_json,
                 on_payload: Callable[[object], None] | None = None, canada_only: bool = True):
        self.token = token
        self.company = company or token
        self.name = f"greenhouse:{token}"
        self.get_json = get_json  # injectable for tests (recorded JSON, no network)
        self.on_payload = on_payload  # e.g. archive.saver: keeps the raw payload for rebuilds
        self.canada_only = canada_only
        self.skipped_non_canada = 0

    def fetch(self) -> Iterable[RawPosting]:
        data = self.get_json(API.format(token=self.token), {"content": "true"})
        if self.on_payload:
            self.on_payload(data)
        out = []
        for job in data.get("jobs", []):
            location = (job.get("location") or {}).get("name")
            content = job.get("content") or ""
            if self.canada_only and not is_canadian(location, html_to_text(content)):
                self.skipped_non_canada += 1
                continue
            published = job.get("first_published") or job.get("updated_at")
            out.append(RawPosting(
                source="greenhouse", source_id=f"{self.token}:{job['id']}", url=job.get("absolute_url"),
                title=job.get("title", "").strip(), company=job.get("company_name") or self.company,
                location_text=location, description_html=content,
                published_at=datetime.fromisoformat(published) if published else None,
                raw={"board": self.token, "id": job["id"]}))
        return out

    def health(self) -> dict:
        try:
            data = self.get_json(API.format(token=self.token), {"content": "false"})
            return {"source": self.name, "ok": True, "jobs": len(data.get("jobs", []))}
        except Exception as e:  # noqa: BLE001 - health must report, not raise
            return {"source": self.name, "ok": False, "error": str(e)[:200]}
