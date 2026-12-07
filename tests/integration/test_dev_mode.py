"""DEV_MODE: scoring internals, the raw posting text and the Lab reach the browser only in dev mode.

The gate is in the API response itself (backend/app/schemas.py MatchOut / PostingDetailOut and
backend/app/routers/admin.py admin_user), so these tests read the JSON, not the UI.
"""

import pytest

from backend.app import models  # noqa: F401  (registers the tables before the first fixture creates them)
from backend.app.config import get_settings
from backend.app.schemas import MATCH_DEBUG_FIELDS
from tests.conftest import pid

LAB_ENDPOINTS = [("get", "/v1/evals/runs"), ("get", "/v1/admin/runs"), ("get", "/v1/admin/llm-stats"),
                 ("post", "/v1/admin/ingest/run")]
TEXT = ("Junior Data Analyst - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
        "- Excel and Power BI\n- Bachelor's degree\n")


def _responses(client, ana, seeded) -> dict:
    """Every response that carries a match: feed item, job detail, Check a job."""
    feed = client.get("/v1/jobs/feed", headers=ana).json()
    job = client.get(f"/v1/jobs/{pid(seeded, 'fx-005')}", headers=ana).json()
    analyzed = client.post("/v1/analyze", headers=ana, json={"text": TEXT}).json()
    return {"feed": feed, "job": job, "analyze": analyzed}


def test_auth_config_says_dev_mode_off_by_default(client):
    assert client.get("/v1/auth/config").json()["dev_mode"] is False


def test_debug_fields_and_raw_text_absent_without_dev_mode(client, ana, seeded):
    r = _responses(client, ana, seeded)
    matches = [r["feed"]["items"][0]["match"], r["job"]["match"], r["analyze"]["match"]]
    for m in matches:
        assert not set(MATCH_DEBUG_FIELDS) & set(m), m.keys()
        # What a user needs is still there.
        assert m["fit_label"] in ("strong", "possible", "weak") and m["gates"] and m["reasons"]
    for posting in (r["job"]["posting"], r["analyze"]["posting"]):
        assert "description" not in posting
        assert "url" in posting and posting["requirements"] is not None


def test_debug_fields_and_raw_text_present_with_dev_mode(client, ana, seeded, dev_mode):
    assert client.get("/v1/auth/config").json()["dev_mode"] is True
    r = _responses(client, ana, seeded)
    for m in (r["feed"]["items"][0]["match"], r["job"]["match"], r["analyze"]["match"]):
        assert set(MATCH_DEBUG_FIELDS) <= set(m)
        assert len(m["scorers"]) >= 8 and m["explanations"]
    assert r["job"]["posting"]["description"] and "SQL" in r["analyze"]["posting"]["description"]


@pytest.mark.parametrize(("method", "path"), LAB_ENDPOINTS)
def test_lab_endpoints_are_404_without_dev_mode(client, ana, method, path):
    res = getattr(client, method)(path, headers=ana)
    assert res.status_code == 404 and res.json()["code"] == "not_found"


@pytest.mark.parametrize(("method", "path"), LAB_ENDPOINTS[:3])
def test_lab_endpoints_open_with_dev_mode(client, ana, dev_mode, method, path):
    assert getattr(client, method)(path, headers=ana).status_code == 200


def test_listed_admin_keeps_lab_api_without_dev_mode(client, ana, ben, monkeypatch):
    """An operator in ADMIN_EMAILS can still start an ingest on a server where users never see the Lab."""
    monkeypatch.setenv("ADMIN_EMAILS", "ana.demo@example.com")
    get_settings.cache_clear()
    try:
        assert client.get("/v1/admin/runs", headers=ana).status_code == 200
        assert client.get("/v1/admin/runs", headers=ben).status_code == 404
    finally:
        monkeypatch.setenv("ADMIN_EMAILS", "")
        get_settings.cache_clear()
