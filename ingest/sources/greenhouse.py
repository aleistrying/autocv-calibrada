"""Greenhouse public Job Board API: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"""

from collections.abc import Callable, Iterable
from datetime import datetime

from ingest.contracts import RawPosting
from ingest.normalize import html_to_text
from ingest.sources.base import AtsSource
from ingest.sources.http import polite_get_json

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


class GreenhouseSource(AtsSource):
    """One Greenhouse board. Only Canadian (or remote-in-Canada) postings are yielded, unless `canada_only` is
    False (the cross-profession dataset, scripts/fetch_diverse.py, keeps every location)."""

    def __init__(self, token: str, company: str | None = None, get_json: Callable = polite_get_json,
                 on_payload: Callable[[object], None] | None = None, canada_only: bool = True):
        super().__init__(get_json, on_payload, canada_only)
        self.token = token
        self.company = company or token
        self.name = f"greenhouse:{token}"

    def fetch(self) -> Iterable[RawPosting]:
        """One request with full content; non-Canadian jobs are skipped (counted). Raw payload goes to on_payload."""
        data = self.get_json(API.format(token=self.token), {"content": "true"})
        self._keep_payload(data)
        out = []
        for job in data.get("jobs", []):
            location = (job.get("location") or {}).get("name")
            content = job.get("content") or ""
            if self._outside_canada(location, html_to_text(content)):
                continue
            published = job.get("first_published") or job.get("updated_at")
            out.append(RawPosting(
                source="greenhouse", source_id=f"{self.token}:{job['id']}", url=job.get("absolute_url"),
                title=job.get("title", "").strip(), company=job.get("company_name") or self.company,
                location_text=location, description_html=content,
                published_at=datetime.fromisoformat(published) if published else None,
                raw={"board": self.token, "id": job["id"]}))
        return out

    def _health_jobs(self) -> int:
        return len(self.get_json(API.format(token=self.token), {"content": "false"}).get("jobs", []))
