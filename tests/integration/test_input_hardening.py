"""Odd but possible inputs get a 4xx, never a 500: ids past the database's integer range, NUL characters, explicit
nulls in a fact patch, non-ASCII digits in a list of ids, and session tokens with malformed claims.

Found in the backend review of Dec 7 by sending each of these to a running API."""

import time

import jwt
import pytest

from backend.app import models  # noqa: F401 - registers the tables when this file runs alone
from backend.app.config import get_settings

HUGE = 10**30  # past SQLite's 64-bit and Postgres's 32-bit integer columns


@pytest.mark.parametrize("method,path,body", [
    ("get", f"/v1/jobs/{HUGE}", None),
    ("patch", f"/v1/profile/facts/{HUGE}", {"value": "x"}),
    ("post", "/v1/applications", {"posting_id": HUGE, "status": "saved"}),
    ("post", "/v1/feedback", {"target_type": "match", "target_id": HUGE, "value": 1}),
    ("post", "/v1/feedback", {"target_type": "agent_answer", "target_id": HUGE, "value": 1}),
    ("post", "/v1/agent/approve", {"run_id": HUGE}),
    ("put", "/v1/profile", {"preferences": {"min_salary_cad": HUGE}}),
])
def test_out_of_range_numbers_are_a_client_error(client, ana, method, path, body):
    r = getattr(client, method)(path, headers=ana, **({"json": body} if body is not None else {}))
    assert 400 <= r.status_code < 500, r.text
    assert r.json()["code"] in ("not_found", "validation_error", "invalid_value")


def test_skill_gaps_ignores_ids_that_are_not_plain_digits(client, ana):
    """"²".isdigit() is True but int("²") raises: the list parser must skip it, not crash."""
    r = client.get("/v1/skills/gaps?posting_ids=1,²,٣", headers=ana)
    assert r.status_code == 200, r.text
    assert r.json()["posting_ids"] == [1]


def test_pasted_job_with_nul_characters_is_stored_without_them(client, ana):
    """Postgres text columns refuse NUL (0x00); a paste or a PDF's extracted text can carry one."""
    text = "Data analyst\x00 in Toronto. SQL, Python and Tableau. Three years of experience.\x00"
    r = client.post("/v1/analyze", json={"text": text}, headers=ana)
    assert r.status_code == 201, r.text
    assert "\x00" not in r.json()["posting"]["title"]


@pytest.mark.parametrize("field", ["kind", "value", "confirmed"])
def test_fact_patch_with_explicit_null_for_a_required_field_is_422(client, ana, field):
    fact_id = client.get("/v1/profile", headers=ana).json()["facts"][0]["id"]
    r = client.patch(f"/v1/profile/facts/{fact_id}", json={field: None}, headers=ana)
    assert r.status_code == 422, r.text


def test_fact_patch_with_null_for_an_optional_field_still_clears_it(client, ana):
    fact_id = client.get("/v1/profile", headers=ana).json()["facts"][0]["id"]
    r = client.patch(f"/v1/profile/facts/{fact_id}", json={"level": None, "years": None}, headers=ana)
    assert r.status_code == 200 and r.json()["level"] is None


@pytest.mark.parametrize("claims", [
    {},                      # no "sub"
    {"sub": "abc"},          # not a number
    {"sub": str(HUGE)},      # past the id column
])
def test_signed_token_with_malformed_subject_is_401(client, claims):
    now = int(time.time())
    token = jwt.encode({**claims, "iat": now, "exp": now + 600}, get_settings().JWT_SECRET, algorithm="HS256")
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and r.json()["code"] == "unauthorized", r.text


def test_new_fact_with_end_before_start_is_refused_like_an_edit(client, ana):
    """PATCH refuses inverted dates (invalid_dates); adding the fact through PUT /v1/profile stored them."""
    fact = {"kind": "experience", "value": "Analyst", "start_date": "2024-01-01", "end_date": "2020-01-01"}
    r = client.put("/v1/profile", json={"new_facts": [fact]}, headers=ana)
    assert r.status_code == 422 and r.json()["code"] == "invalid_dates", r.text
    assert all(f["value"] != "Analyst" or f["start_date"] != "2024-01-01" for f in client.get(
        "/v1/profile", headers=ana).json()["facts"])
