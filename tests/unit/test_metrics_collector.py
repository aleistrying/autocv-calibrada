"""backend/app/metrics.py: the in-process counters behind the Monitoring page, fed by log_event."""

import pytest

from backend.app import metrics
from backend.app.observability import log_event


@pytest.fixture(autouse=True)
def fresh():
    metrics.install()
    metrics.reset()
    yield
    metrics.reset()


@pytest.mark.parametrize(("route", "group"), [("/v1/jobs/{posting_id}", "jobs"), ("/v1/me", "me"),
                                              ("/health", "health"), ("-", "unmatched"), ("", "unmatched")])
def test_route_group(route, group):
    assert metrics.route_group(route) == group


def test_http_requests_guardrails_uploads_and_embeddings_are_counted():
    log_event("http.request", route="/v1/jobs/{posting_id}", status=200, duration_ms=12.0)
    log_event("http.request", route="/v1/profile/cv", status=413, duration_ms=3.0, error_code="file_too_large")
    log_event("http.request", route="/v1/agent/ask", status=403, duration_ms=1.0, error_code="demo_read_only")
    log_event("http.request", route="/v1/admin/metrics", status=200, duration_ms=50.0)  # the page's own poll
    log_event("ratelimit.hit", scope="quota", kind="analyze")
    log_event("ratelimit.hit", scope="req-ip")
    log_event("embed.cache", requested=10, memo_hits=4, db_hits=3, misses=3)
    samples = metrics.requests_since(0)
    assert [(s.group, s.status) for s in samples] == [("jobs", 200), ("profile", 413), ("agent", 403)]
    assert metrics.guardrail_hits() == {"demo_read_only": 1, "quota_analyze": 1, "req-ip": 1}
    assert metrics.upload_rejections() == {"file_too_large": 1}
    assert metrics.embedding_counts() == {"batches": 1, "requested": 10, "memo_hits": 4, "db_hits": 3, "misses": 3}


def test_install_twice_does_not_double_count():
    metrics.install()
    log_event("http.request", route="/v1/me", status=200, duration_ms=1.0)
    assert len(metrics.requests_since(0)) == 1
