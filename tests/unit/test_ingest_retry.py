"""In-run retry of postings whose LLM extraction timed out (ingest/pipeline.py)."""

import logging
import subprocess
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

import ai.llm
from ai.contracts import LLMError
from ai.llm import FakeProvider
from backend.app.config import get_settings
from backend.app.models import Posting
from ingest.contracts import RawPosting
from ingest.pipeline import is_transient, retry_provider, run_source


class ListSource:
    """A source whose postings have no requirements, so the ingest asks the LLM for them."""

    name = "retry_test"

    def __init__(self, n: int):
        self.n = n

    def fetch(self):
        for i in range(self.n):
            yield RawPosting(source=self.name, source_id=f"r-{i}", title=f"Data Analyst {i}", company="Example Co",
                             location_text="Toronto, ON", published_at=datetime(2026, 12, 1, tzinfo=UTC),
                             description_html=f"<p>Posting {i}.</p><p>Must have: Experience with SQL.</p>")

    def health(self) -> dict:
        return {"ok": True}


class FlakyProvider(FakeProvider):
    """The fake LLM, except that the first `fails` job_extract calls for each posting raise `error()`."""

    def __init__(self, error, fails: int = 1, only: str | None = None):
        super().__init__()
        self.error, self.fails, self.only = error, fails, only
        self.calls: dict[str, int] = {}

    def complete(self, req):
        if req.prompt_name == "job_extract":
            key = next((f"Posting {i}." for i in range(10) if f"Posting {i}." in req.user), "")
            self.calls[key] = self.calls.get(key, 0) + 1
            if (self.only is None or key == self.only) and self.calls[key] <= self.fails:
                raise self.error()
        return super().complete(req)


def timeout_error():
    try:
        raise httpx.ReadTimeout("read timed out")
    except httpx.ReadTimeout as e:
        raise LLMError("openai_compat: ReadTimeout: read timed out") from e


def invalid_json_error():
    return LLMError("fake/fake-rules-v1 returned invalid JSON for job_extract after 1 retry: x")


@pytest.fixture
def flaky(monkeypatch):
    def use(provider):
        monkeypatch.setattr(ai.llm, "get_provider", lambda role="main": provider)
        return provider
    return use


def _run(session, n=3):
    run = run_source(session, ListSource(n))
    session.commit()
    return run


def test_timeout_once_is_recovered_in_the_same_run(session, flaky):
    provider = flaky(FlakyProvider(timeout_error, fails=1, only="Posting 1."))
    run = _run(session)
    assert run.status == "ok"
    assert run.counts["new"] == 3 and run.counts["errors"] == 0
    assert (run.counts["retried"], run.counts["recovered"], run.counts["retry_failed"]) == (1, 1, 0)
    assert provider.calls["Posting 1."] == 2
    stored = session.scalars(select(Posting).where(Posting.source == "retry_test")).all()
    assert len(stored) == 3 and all(p.requirements for p in stored)


def test_timeout_twice_counts_one_error_and_retries_only_once(session, flaky):
    provider = flaky(FlakyProvider(timeout_error, fails=5, only="Posting 0."))
    run = _run(session)
    assert (run.counts["retried"], run.counts["recovered"], run.counts["retry_failed"]) == (1, 0, 1)
    assert run.counts["errors"] == 1 and run.counts["new"] == 2
    assert provider.calls["Posting 0."] == 2  # first pass + one retry, never more
    assert session.scalar(select(Posting).where(Posting.source_id == "r-0")) is None


def test_permanent_errors_are_never_retried(session, flaky):
    provider = flaky(FlakyProvider(invalid_json_error, fails=5, only="Posting 2."))
    run = _run(session)
    assert run.counts["errors"] == 1 and run.counts["retried"] == 0
    assert provider.calls["Posting 2."] == 1


def test_no_failures_means_no_retry_counts(session):
    run = _run(session, n=2)
    assert run.counts["new"] == 2
    assert (run.counts["retried"], run.counts["recovered"], run.counts["retry_failed"], run.counts["errors"]) \
        == (0, 0, 0, 0)


def test_retry_logs_ids_only(session, flaky, caplog, monkeypatch):
    # alembic's fileConfig (migration tests) disables existing loggers; switch this one back on for the test
    monkeypatch.setattr(logging.getLogger("calibrada.ingest"), "disabled", False)
    flaky(FlakyProvider(timeout_error, fails=5, only="Posting 1."))
    with caplog.at_level("INFO", logger="calibrada.ingest"):
        _run(session)
    text = caplog.text
    assert "r-1" in text and "ReadTimeout" in text
    assert "read timed out" not in text and "Posting 1." not in text  # no error message, no posting text


@pytest.mark.parametrize("make, expected", [
    (timeout_error, True),
    (lambda: LLMError("openai_compat: HTTP 503"), True),
    (lambda: LLMError("openai_compat: HTTP 429"), True),
    (lambda: LLMError("openai_compat: HTTP 400"), False),
    (invalid_json_error, False),
    (lambda: ValueError("bad salary"), False),
])
def test_is_transient(make, expected):
    try:
        raise make()
    except Exception as e:  # noqa: BLE001
        assert is_transient(e) is expected


def test_is_transient_follows_the_cause_chain():
    try:
        try:
            raise subprocess.TimeoutExpired("claude", 60)
        except subprocess.TimeoutExpired as inner:
            raise LLMError("cli: something") from inner
    except LLMError as e:
        assert is_transient(e)
    assert is_transient(TimeoutError()) and is_transient(httpx.ConnectError("refused"))


def test_retry_provider_uses_the_longer_timeout(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_TIMEOUT_S", "0")
    get_settings.cache_clear()
    assert retry_provider() is None  # 0 = retry with the normal provider and timeout
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:9/v1")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_RETRY_TIMEOUT_S", "180")
    get_settings.cache_clear()
    try:
        assert retry_provider().timeout_s == 180
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
