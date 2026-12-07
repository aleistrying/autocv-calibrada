"""backend/app/observability.py: the one logging function, its redaction guard, context and handlers.

Every value planted here is invented.
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from pydantic import BaseModel, ValidationError

from backend.app import observability as obs
from backend.app.errors import AppError

NAME, EMAIL, PHONE = "Zelda Quorvex", "zelda.quorvex@example.com", "+1 (416) 555-0199"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI0MiJ9.c2lnbmF0dXJlLXNpZ25hdHVyZQ"
API_KEY = "sk-test-abcdefghijklmnopqrstuvwx"
CV_TEXT = f"{NAME}\n{EMAIL} | {PHONE}\nzzcvmarker SQL, Python"
NEEDLES = [NAME, "Quorvex", EMAIL, "555-0199", JWT, API_KEY, "zzcvmarker", "hunter2-password"]


@pytest.fixture
def records():
    """Every event record, as the sinks receive it (already redacted)."""
    got: list[dict] = []
    remove = obs.add_sink(got.append)
    yield got
    remove()


def _render(record: dict, fmt: str = "json") -> str:
    """The line a handler would write for this event record."""
    log_record = logging.LogRecord("calibrada.events", logging.INFO, __file__, 1, record["event"], None, None)
    log_record.event_record = record
    return obs._Formatter(fmt).format(log_record)


# ------------------------------------------------------------------------------------------ the redaction guard
@pytest.mark.parametrize("key", ["text", "cv_text", "prompt", "prompt_text", "content", "body", "password",
                                 "access_token", "id_token", "authorization", "api_key", "LLM_API_KEY", "email",
                                 "phone", "name", "display_name", "filename", "question", "answer", "evidence_quote",
                                 "value", "summary", "args", "webhook_url", "secret"])
def test_sensitive_keys_are_masked(key):
    assert obs.safe_fields({key: "anything at all"})[key] == obs.REDACTED


@pytest.mark.parametrize("key", ["text_chars", "cv_chars", "input_tokens", "output_tokens", "prompt_version",
                                 "prompt_name", "tool_name", "tool_names", "question_chars", "facts_count",
                                 "error_code", "status", "route", "duration_ms", "arg_names", "content_hash"])
def test_metadata_keys_are_kept(key):
    assert obs.safe_fields({key: 7})[key] == 7


def test_a_counts_dict_keeps_its_labels_and_numbers_only():
    out = obs.safe_fields({"redaction_counts": {"email": 1, "phone": 2, "name": 1, "oops": EMAIL}})
    assert out["redaction_counts"] == {"email": 1, "phone": 2, "name": 1}


def test_strings_are_scrubbed_and_truncated_wherever_they_are():
    out = obs.safe_fields({"error": f"mail {EMAIL} call {PHONE} jwt {JWT} key {API_KEY} Bearer abc.def",
                           "nested": {"detail": f"to {EMAIL}", "deeper": {"x": {"y": {"z": 1}}}},
                           "items": [EMAIL] * 30, "long": "a" * 1000})
    dumped = json.dumps(out)
    for needle in (EMAIL, "555-0199", JWT, API_KEY, "abc.def"):
        assert needle not in dumped, needle
    assert "[email]" in out["error"] and "[phone]" in out["error"] and "[token]" in out["error"]
    assert len(out["items"]) == obs.MAX_ITEMS + 1 and out["items"][-1] == "...(+10 items)"
    assert out["long"].startswith("a" * obs.MAX_STRING) and out["long"].endswith("(+800 chars)")
    assert out["nested"]["deeper"]["x"]["y"] == "[1 keys]"  # nesting is capped at MAX_DEPTH


def test_ids_dates_and_hex_trace_ids_are_not_mistaken_for_phones():
    text = "posting 1234567890 on 2026-12-07 trace e702e2268925 took 12.5 s"
    assert obs.scrub_text(text) == text


def test_exception_messages_are_logged_only_for_safe_types():
    assert obs.safe_error(RuntimeError(f"could not parse {CV_TEXT}")) is None
    assert obs.safe_error(ValueError(CV_TEXT)) is None
    assert obs.safe_error(AppError(404, "not_found", "Job not found.")) == "Job not found."
    assert obs.safe_error(httpx.ConnectError("connection refused")) == "connection refused"

    class M(BaseModel):
        years: int

    with pytest.raises(ValidationError) as e:
        M(years=CV_TEXT)
    assert obs.safe_error(e.value) == "years: int_parsing"  # field path and type, never the input


# ------------------------------------------------------------------------------------------ log_event and friends
def test_log_event_adds_time_level_trace_and_user_and_never_the_secrets(records):
    with obs.log_context() as ctx:
        obs.bind(user_id=42)
        obs.log_event("cv.upload", duration_ms=12.345, cv_text=CV_TEXT, email=EMAIL, password="hunter2-password",
                      authorization=f"Bearer {JWT}", api_key=API_KEY, size_bytes=2048,
                      note=f"from {EMAIL}, {PHONE}")
    rec = records[-1]
    assert rec["event"] == "cv.upload" and rec["level"] == "info" and rec["ts"].endswith("Z")
    assert rec["trace_id"] == ctx["trace_id"] and len(rec["trace_id"]) == 12 and rec["user_id"] == 42
    assert rec["duration_ms"] == 12.3 and rec["size_bytes"] == 2048
    line = _render(rec) + _render(rec, "text")
    for needle in NEEDLES + ["555-0199"]:
        assert needle not in line, needle


def test_outside_a_request_there_is_no_trace_id(records):
    obs.log_event("app.start")
    assert "trace_id" not in records[-1] and obs.current_trace_id() is None


def test_timed_logs_duration_and_failure_code(records):
    with obs.timed("feed.load", sort="fit") as log:
        log["shown_count"] = 3
    ok = records[-1]
    assert ok["ok"] is True and ok["shown_count"] == 3 and ok["duration_ms"] >= 0

    with pytest.raises(AppError), obs.timed("cv.read"):
        raise AppError(422, "no_text", "We found no text.")
    bad = records[-1]
    assert (bad["ok"], bad["level"], bad["error_code"], bad["error_type"]) == (False, "warning", "no_text", "AppError")

    with pytest.raises(RuntimeError), obs.timed("extract.cv"):
        raise RuntimeError(CV_TEXT)
    assert records[-1]["level"] == "error" and "zzcvmarker" not in json.dumps(records[-1])


def test_log_exception_has_the_stack_but_not_the_message(records):
    try:
        raise ValueError(CV_TEXT)
    except ValueError as e:
        obs.log_exception("http.unhandled_error", e)
    rec = records[-1]
    assert rec["error_type"] == "ValueError" and "error" not in rec
    assert any("test_observability.py" in frame for frame in rec["stack"])
    assert "zzcvmarker" not in json.dumps(rec)


def test_worker_threads_keep_the_trace_id(records):
    with obs.log_context() as ctx, ThreadPoolExecutor(2) as pool:
        list(pool.map(obs.in_context(lambda i: obs.log_event("llm.call", i=i)), range(3)))
    assert [r["trace_id"] for r in records[-3:]] == [ctx["trace_id"]] * 3


def test_a_broken_sink_never_breaks_the_caller(records):
    def broken(_record):
        raise RuntimeError("sink down")

    remove = obs.add_sink(broken)
    try:
        assert obs.log_event("still.works")["event"] == "still.works"
    finally:
        remove()


def test_log_http_records_host_status_and_time_only(records):
    obs.log_http("job_board", "boards-api.greenhouse.io", 503, 120.0)
    rec = records[-1]
    assert (rec["event"], rec["host"], rec["status"], rec["ok"], rec["level"]) == \
        ("http.outbound", "boards-api.greenhouse.io", 503, False, "warning")


# ------------------------------------------------------------------------------------------ handlers
def test_configure_writes_json_lines_with_the_trace_id_for_plain_loggers_too(tmp_path):
    try:
        obs.configure(fmt="text", log_dir=str(tmp_path), force=True)
        with obs.log_context() as ctx:
            obs.log_event("auth.login", method="password", ok=False, email=EMAIL)
            logging.getLogger("calibrada.ingest").warning("posting %s failed for %s", "r-1", EMAIL)
            try:
                raise RuntimeError(CV_TEXT)
            except RuntimeError:
                logging.getLogger("calibrada.test").exception("boom")
        lines = [json.loads(x) for x in (tmp_path / obs.LOG_FILE).read_text(encoding="utf-8").splitlines()]
    finally:
        obs.configure(force=True)  # back to the test settings (conftest: LOG_DIR in a temp folder)
    mine = [x for x in lines if x.get("trace_id") == ctx["trace_id"]]
    assert [x["event"] for x in mine] == ["auth.login", "log", "log"]
    assert mine[1]["logger"] == "calibrada.ingest" and "r-1" in mine[1]["msg"] and "[email]" in mine[1]["msg"]
    assert mine[2]["error_type"] == "RuntimeError" and mine[2]["stack"]
    raw = json.dumps(mine)
    for needle in NEEDLES:
        assert needle not in raw, needle


def test_text_format_is_one_readable_line():
    line = _render({"ts": "2026-12-07T10:00:00.000Z", "level": "warning", "event": "http.request",
                    "trace_id": "e702e2268925", "status": 404, "route": "/v1/agent/approve"}, "text")
    assert line == ("2026-12-07T10:00:00.000Z WARNING http.request trace_id=e702e2268925 status=404 "
                    "route=/v1/agent/approve")


def test_no_logged_field_in_the_code_base_is_masked_by_mistake():
    """Every keyword passed to log_event/timed/log_http/log_exception (and `log.update` / `log[...]` inside a
    timed block) is metadata. If this fails, the guard would print [redacted] for a field meant to be read:
    rename it with a metadata suffix (_count, _chars, _id...) or stop logging it."""
    import ast
    from pathlib import Path

    from backend.app.config import REPO_ROOT

    masked = set()
    for path in [p for pkg in ("backend", "ai", "ingest") for p in (REPO_ROOT / pkg).rglob("*.py")]:
        for node in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                fn = node.func
                name = getattr(fn, "id", None) or getattr(fn, "attr", None)
                is_log_update = name == "update" and getattr(getattr(fn, "value", None), "id", "") == "log"
                if name in ("log_event", "timed", "log_http", "log_exception") or is_log_update:
                    masked |= {(k.arg, path.name) for k in node.keywords if k.arg and obs.is_sensitive_key(k.arg)}
            elif isinstance(node, ast.Subscript) and getattr(node.value, "id", "") == "log" \
                    and isinstance(node.slice, ast.Constant) and obs.is_sensitive_key(str(node.slice.value)):
                masked.add((node.slice.value, path.name))
    assert not masked
