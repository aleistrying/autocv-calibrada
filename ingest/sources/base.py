"""What every job-board (ATS) adapter shares: Greenhouse, Lever, Ashby and SmartRecruiters.

Each adapter keeps its own URL, payload shape and RawPosting mapping; this class holds the parts that were copied
four times: the injectable `get_json`, the optional raw-payload hook, the Canada filter with its skip counter, and
the health check that reports instead of raising.
"""

from collections.abc import Callable

from ingest.normalize import is_canadian
from ingest.sources.http import polite_get_json


class AtsSource:
    """Base for one board. Subclasses set `name` in __init__ and implement `fetch()` and `_health_jobs()`."""

    name: str

    def __init__(self, get_json: Callable = polite_get_json, on_payload: Callable[[object], None] | None = None,
                 canada_only: bool = True):
        self.get_json = get_json  # injectable for tests (recorded JSON, no network)
        self.on_payload = on_payload  # e.g. archive.saver: keeps the raw payload for rebuilds
        self.canada_only = canada_only
        self.skipped_non_canada = 0

    def _keep_payload(self, data: object) -> None:
        """Hand the raw payload to `on_payload` when one is set."""
        if self.on_payload:
            self.on_payload(data)

    def _outside_canada(self, location: str | None, text: str) -> bool:
        """True (and counted) when `canada_only` is on and the posting is neither in Canada nor remote-in-Canada."""
        if self.canada_only and not is_canadian(location, text):
            self.skipped_non_canada += 1
            return True
        return False

    def _health_jobs(self) -> int:
        """One cheap request; the number of jobs the board reports."""
        raise NotImplementedError

    def health(self) -> dict:
        """{"source", "ok", "jobs"} on success, {"source", "ok": False, "error"} (truncated) on any failure."""
        try:
            return {"source": self.name, "ok": True, "jobs": self._health_jobs()}
        except Exception as e:  # noqa: BLE001 - health must report, not raise
            return {"source": self.name, "ok": False, "error": str(e)[:200]}
