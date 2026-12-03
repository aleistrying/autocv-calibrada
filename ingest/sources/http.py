"""Polite HTTP for public job-board APIs: 1 request/second, 10 s timeout, generic User-Agent."""

import threading
import time

import httpx

from ingest.contracts import MIN_SECONDS_BETWEEN_REQUESTS, REQUEST_TIMEOUT_S, USER_AGENT

_lock = threading.Lock()
_last_request = 0.0


def polite_get_json(url: str, params: dict | None = None):
    """GET a JSON document, waiting so we never exceed one request per second (process-wide)."""
    global _last_request
    with _lock:
        wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    resp = httpx.get(url, params=params, timeout=REQUEST_TIMEOUT_S, headers={"User-Agent": USER_AGENT},
                     follow_redirects=True)
    resp.raise_for_status()
    return resp.json()
