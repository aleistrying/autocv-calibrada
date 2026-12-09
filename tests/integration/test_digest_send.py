"""Slack digest addressed to one user, and the demo trigger POST /v1/admin/digest/send."""

from datetime import date

import pytest

import ingest.alerts.slack as slack
from backend.app.config import get_settings
from backend.app.routers import admin

ITEM = {"title": "Data Analyst", "company": "Acme", "city": "Ottawa", "work_mode": "remote", "fit_label": "strong",
        "fit": 0.8, "url": None, "missing": [], "reason": "Skills match"}
DAY = date(2026, 12, 9)


def _blocks_text(payload):
    return str(payload["blocks"]) + payload["text"]


def test_demo_user_header_and_to_line_show_the_email():
    p = slack.digest_payload("Ana", [ITEM], 10, email="ana.demo@example.com", is_demo=True, today=DAY)
    assert p["blocks"][0]["text"]["text"] == "Daily digest for Ana"
    assert p["blocks"][1]["elements"][0]["text"] == "To: Ana · ana.demo@example.com · 2026-12-09"
    assert "To: Ana · ana.demo@example.com" in p["text"]


@pytest.mark.parametrize("items", [[ITEM], []])
def test_real_user_never_shows_the_email(items):
    p = slack.digest_payload("Rosa", items, 10, email="rosa@gmail.com", is_demo=False, today=DAY)
    assert p["blocks"][0]["text"]["text"] == "Daily digest for Rosa"
    assert p["blocks"][1]["elements"][0]["text"] == "To: Rosa · 2026-12-09"
    assert "rosa@gmail.com" not in _blocks_text(p)


@pytest.fixture
def digest(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "ana.demo@example.com")
    get_settings.cache_clear()
    admin._digest_last.clear()
    sent = []

    def capture(text, payload=None):
        sent.append(payload)
        return {"sent": True, "status": 200}

    monkeypatch.setattr(slack, "send", capture)
    yield sent
    monkeypatch.setenv("ADMIN_EMAILS", "")
    get_settings.cache_clear()
    admin._digest_last.clear()


def test_endpoint_sends_one_digest_for_the_caller_only(client, ana, digest):
    r = client.post("/v1/admin/digest/send", headers=ana)
    assert r.status_code == 200
    body = r.json()
    assert body["sent"] is True and body["jobs"] >= 1
    assert body["preview"].startswith("AutoCV Calibrada for Ana") and "To: Ana" in body["preview"]
    assert set(body) == {"sent", "jobs", "preview"}  # no webhook, nothing else
    assert len(digest) == 1 and digest[0]["blocks"][0]["text"]["text"] == "Daily digest for Ana (demo)"
    assert "Ben" not in _blocks_text(digest[0])


def test_endpoint_is_admin_only(client, ana, ben, digest):
    assert client.post("/v1/admin/digest/send", headers=ben).status_code in (403, 404)
    assert digest == []
    assert client.post("/v1/admin/digest/send").status_code in (401, 403)


def test_endpoint_refuses_a_non_admin_even_when_dev_mode_opens_the_lab(client, ana, dev_mode, monkeypatch, digest):
    monkeypatch.setenv("ADMIN_EMAILS", "")  # empty list: the Lab is open in dev mode, the shared webhook is not
    get_settings.cache_clear()
    assert client.post("/v1/admin/digest/send", headers=ana).status_code == 403
    assert digest == []


def test_endpoint_is_rate_limited_per_user(client, ana, digest):
    assert client.post("/v1/admin/digest/send", headers=ana).status_code == 200
    r = client.post("/v1/admin/digest/send", headers=ana)
    assert r.status_code == 429 and len(digest) == 1
