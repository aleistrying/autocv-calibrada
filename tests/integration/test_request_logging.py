"""Request logging end to end: one line per request with the trace id the user sees, unhandled errors with their
stack, and a CV upload whose logs hold sizes and counts but none of the CV. The CV is synthetic."""

import json

import pytest

from backend.app import observability as obs
from backend.app.services.demo_data import render_pdf

NAME, EMAIL, PHONE = "Quilla Vantorpe", "quilla.vantorpe@example.com", "+1 416 555 0142"
CV = (f"{NAME}\nData Analyst | Toronto, ON\n{EMAIL} | {PHONE}\n\nEXPERIENCE\n"
      "Data Analyst, Northwind Example Co (fictional), Toronto - 2019 to present\n"
      "- Wrote zzlogmarker SQL dashboards every week.\n\nSKILLS\nSQL, Python, Power BI\n")


@pytest.fixture
def records():
    got: list[dict] = []
    remove = obs.add_sink(got.append)
    yield got
    remove()


def _file_lines() -> list[dict]:
    path = obs.log_file()
    assert path, "the tests configure a log file (conftest LOG_DIR)"
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def test_a_failing_request_logs_the_trace_id_the_user_sees(client, ana, records):
    r = client.post("/v1/agent/approve", json={"run_id": 999999}, headers=ana)
    assert r.status_code == 404
    trace = r.json()["trace_id"]
    assert trace and r.headers["X-Trace-Id"] == trace  # body and header carry the same id
    line = next(x for x in _file_lines() if x.get("trace_id") == trace and x["event"] == "http.request")
    assert (line["method"], line["route"], line["status"], line["error_code"]) == \
        ("POST", "/v1/agent/approve", 404, "not_found")
    assert line["level"] == "warning" and isinstance(line["user_id"], int) and line["duration_ms"] >= 0
    approve = next(x for x in records if x.get("trace_id") == trace and x["event"] == "agent.approve")
    assert approve["ok"] is False and approve["error_code"] == "not_found"


def test_route_templates_not_filled_in_paths(client, ana, records):
    r = client.get("/v1/jobs/987654", headers=ana)
    line = next(x for x in records if x.get("trace_id") == r.headers["X-Trace-Id"] and x["event"] == "http.request")
    assert line["route"] == "/v1/jobs/{posting_id}"


def test_an_unhandled_error_is_logged_with_its_stack_and_the_user_gets_the_trace_id(client, ana, records,
                                                                                    monkeypatch):
    from backend.app.services import jobs

    def boom(*_args, **_kwargs):
        raise RuntimeError(f"failed while reading {EMAIL} zzlogmarker")

    monkeypatch.setattr(jobs, "get_feed", boom)
    r = client.get("/v1/jobs/feed", headers=ana)
    assert r.status_code == 500 and r.json()["code"] == "internal_error"
    trace = r.json()["trace_id"]
    assert r.headers["X-Trace-Id"] == trace
    mine = [x for x in _file_lines() if x.get("trace_id") == trace]
    err = next(x for x in mine if x["event"] == "http.unhandled_error")
    assert err["error_type"] == "RuntimeError" and any("test_request_logging.py" in f for f in err["stack"])
    assert next(x for x in mine if x["event"] == "http.request")["status"] == 500
    assert "zzlogmarker" not in json.dumps(mine) and EMAIL not in json.dumps(mine)


def test_validation_errors_log_field_paths_not_input(client, ana, records):
    r = client.post("/v1/agent/approve", json={"run_id": f"{EMAIL} zzlogmarker"}, headers=ana)
    assert r.status_code == 422
    line = next(x for x in records if x.get("trace_id") == r.json()["trace_id"] and x["event"] == "http.request")
    assert line["error_code"] == "validation_error" and "run_id" in line["error_message"]
    assert "zzlogmarker" not in json.dumps(line)


def test_login_events_name_the_method_and_outcome_never_the_email(client, records):
    client.post("/v1/auth/demo", json={"user": "ana"})
    ok = next(x for x in reversed(records) if x["event"] == "auth.login")
    assert (ok["method"], ok["ok"]) == ("demo_persona", True) and isinstance(ok["user_id"], int)
    assert "@" not in json.dumps(ok)


def test_uploading_a_cv_logs_sizes_and_counts_and_none_of_the_cv(client, ana, records):
    before = len(_file_lines())
    files = {"file": ("Quilla_Vantorpe_CV.pdf", render_pdf(CV), "application/pdf")}
    r = client.post("/v1/profile/cv", files=files, headers=ana)
    assert r.status_code == 201, r.text
    trace = r.headers["X-Trace-Id"]
    new = _file_lines()[before:]
    raw = json.dumps(new)
    for needle in (NAME, "Quilla", "Vantorpe", EMAIL, "555 0142", "5550142", "zzlogmarker", "Northwind", "Power BI"):
        assert needle not in raw, needle
    mine = {x["event"]: x for x in new if x.get("trace_id") == trace}
    assert {"cv.read", "extract.cv", "llm.call", "cv.upload", "http.request"} <= set(mine)
    upload = mine["cv.upload"]
    assert upload["ok"] is True and upload["size_bytes"] > 0 and upload["file_type"] == "pdf"
    assert upload["redaction_counts"].get("email") == 1 and upload["redaction_counts"].get("phone") == 1
    assert upload["facts_found_count"] >= 1 and "facts_new_count" in upload
    assert mine["cv.read"]["pages"] == 1 and mine["llm.call"]["prompt_name"] == "cv_extract"
    assert mine["llm.call"]["prompt_version"] and mine["llm.call"]["model"]


def test_the_claim_guard_and_the_proposed_action_type_are_logged_without_words(seeded, records):
    from sqlalchemy import select

    from ai.agent import ask
    from backend.app.models import Posting
    from tests.unit.test_agent_hardening import ScriptedModel, final, tool, user

    pid = seeded.scalar(select(Posting.id).where(Posting.title == "Data Analyst, Public Health"))
    model = ScriptedModel([
        tool("update_application", {"posting_query": "Data Analyst, Public Health", "status": "applied"}),
        final("Done. I have marked zzclaimmarker as applied.", [pid])])
    ask(seeded, user(seeded, "ana"), "Mark the Data Analyst, Public Health job as applied zzquestionmarker",
        provider=model)
    rec = next(x for x in reversed(records) if x["event"] == "agent.ask")
    assert "claim_guard" in rec["guards_fired"] and rec["proposed_action_type"] == "update_application:applied"
    assert rec["tool_names"] == ["update_application"]
    assert "zzclaimmarker" not in json.dumps(rec) and "zzquestionmarker" not in json.dumps(rec)


def test_refused_fact_dates_log_the_field_names_only(client, ana, records):
    sql = next(f for f in client.get("/v1/profile", headers=ana).json()["facts"] if f["value"] == "sql")
    r = client.patch(f"/v1/profile/facts/{sql['id']}", headers=ana,
                     json={"start_date": "2024-06-01", "valid_until": "2024-01-01"})
    assert r.status_code == 422
    rec = next(x for x in records if x["event"] == "fact.invalid_dates")
    assert rec["fields"] == ["start_date", "valid_until"] and rec["trace_id"] == r.json()["trace_id"]
    assert "2024" not in json.dumps(rec)
