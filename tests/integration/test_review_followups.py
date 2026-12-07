"""Follow-ups of the QA review of the running API (2026-12-07): login lockout, the JWT secret check, input
bounds, one feedback vote per item, the DOCX length error and the discovery robots.txt cache.

The approve race is in test_agent_approve_race.py, the claim guard in tests/unit/test_agent_approve_guard.py and
the NAT64 addresses in tests/unit/test_intake.py.
"""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app import ratelimit
from backend.app.config import PLACEHOLDER_JWT_SECRET, Settings, bind_host, check_secrets, get_settings
from backend.app.models import Feedback
from backend.app.services.demo_data import render_docx
from tests.conftest import pid

PASSWORD = "correct horse battery"
OWNER = "owner@example.com"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# ------------------------------------------------------------------ 3. login lockout
@pytest.fixture
def password_on(monkeypatch):
    monkeypatch.setenv("PASSWORD_LOGIN", "true")
    get_settings.cache_clear()
    ratelimit.reset()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def _client_from(address: str) -> TestClient:
    from backend.app.main import app

    return TestClient(app, client=(address, 50000))


def _login(c: TestClient, email: str, password: str):
    return c.post("/v1/auth/login", json={"email": email, "password": password})


def test_a_stranger_cannot_lock_the_owner_out(client, password_on):
    client.post("/v1/auth/register", json={"email": OWNER, "password": PASSWORD, "display_name": "Owner"})
    attacker, owner = _client_from("203.0.113.7"), _client_from("198.51.100.20")
    for _ in range(ratelimit.LOGIN_FAILURES_LIMIT):
        assert _login(attacker, OWNER, "wrong password!").status_code == 401
    assert _login(attacker, OWNER, PASSWORD).status_code == 429  # the attacker's address is slowed down
    assert _login(owner, OWNER, PASSWORD).status_code == 200  # the owner, elsewhere, still signs in


def test_one_address_trying_many_accounts_is_stopped():
    ratelimit.reset()
    try:
        for i in range(ratelimit.LOGIN_IP_FAILURES_LIMIT):
            ratelimit.check_login_attempts(f"user{i}@example.com", "203.0.113.7", now=1000.0)
            ratelimit.record_login_failure(f"user{i}@example.com", "203.0.113.7", now=1000.0)
        with pytest.raises(Exception) as e:
            ratelimit.check_login_attempts("fresh@example.com", "203.0.113.7", now=1001.0)
        assert getattr(e.value, "code", None) == "too_many_attempts"
        ratelimit.check_login_attempts("fresh@example.com", "198.51.100.20", now=1001.0)  # another address: fine
        ratelimit.check_login_attempts("fresh@example.com", "203.0.113.7", now=1000.0 + ratelimit.LOGIN_WINDOW_S + 1)
    finally:
        ratelimit.reset()


def test_the_counters_stay_bounded(monkeypatch):
    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_TRACKED_KEYS", 100)
    try:
        for i in range(1000):  # checking an unknown email stores nothing
            ratelimit.check_login_attempts(f"nobody{i}@example.com", "203.0.113.7", now=1000.0)
        assert len(ratelimit._hits) == 0
        for i in range(1000):  # failures from many addresses: the table keeps its size
            ratelimit.record_login_failure(f"nobody{i}@example.com", f"10.0.{i // 250}.{i % 250}", now=1000.0 + i)
        assert len(ratelimit._hits) <= 100
    finally:
        ratelimit.reset()


# ------------------------------------------------------------------ 3. JWT secret on a dev server
def _settings(monkeypatch, **env) -> Settings:
    for key in ("APP_ENV", "JWT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.20"])
def test_dev_with_the_placeholder_refuses_to_listen_beyond_localhost(monkeypatch, host):
    with pytest.raises(RuntimeError) as e:
        check_secrets(_settings(monkeypatch, APP_ENV="dev"), host)
    assert "JWT_SECRET" in str(e.value) and PLACEHOLDER_JWT_SECRET not in str(e.value)


@pytest.mark.parametrize("host", [None, "127.0.0.1", "localhost", "::1"])
def test_dev_with_the_placeholder_on_localhost_starts_with_a_warning(monkeypatch, caplog, host):
    # Another test's logging.config call (Alembic's fileConfig) can disable loggers created before it.
    monkeypatch.setattr(logging.getLogger("calibrada.config"), "disabled", False)
    with caplog.at_level(logging.WARNING, logger="calibrada.config"):
        check_secrets(_settings(monkeypatch, APP_ENV="dev"), host)
    assert "JWT_SECRET" in caplog.text and PLACEHOLDER_JWT_SECRET not in caplog.text


def test_a_strong_secret_may_listen_anywhere_and_test_stays_quiet(monkeypatch, caplog):
    check_secrets(_settings(monkeypatch, APP_ENV="dev", JWT_SECRET="x" * 32), "0.0.0.0")
    with caplog.at_level(logging.WARNING, logger="calibrada.config"):
        check_secrets(_settings(monkeypatch, APP_ENV="test"), "0.0.0.0")
    assert caplog.text == ""


@pytest.mark.parametrize(("argv", "host"), [
    (["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"], "0.0.0.0"),
    (["uvicorn", "app", "--host=::"], "::"),
    (["uvicorn", "backend.app.main:app", "--reload", "--port", "8000"], None),  # python scripts/dev.py api
])
def test_bind_host_reads_the_uvicorn_flag(monkeypatch, argv, host):
    monkeypatch.delenv("UVICORN_HOST", raising=False)
    assert bind_host(argv) == host


# ------------------------------------------------------------------ 4. input bounds
def _put_prefs(client, headers, **prefs):
    return client.put("/v1/profile", headers=headers, json={"preferences": prefs})


def test_target_titles_are_bounded(client, ana):
    assert _put_prefs(client, ana, target_titles=["Data Analyst"] * 21).status_code == 422
    assert _put_prefs(client, ana, target_titles=["x" * 121]).status_code == 422
    r = _put_prefs(client, ana, target_titles=["Data Analyst", "   ", "x" * 120])
    assert r.status_code == 200 and r.json()["preferences"]["target_titles"] == ["Data Analyst", "x" * 120]


def test_blank_relocation_entries_are_dropped(client, ana):
    r = _put_prefs(client, ana, open_to_relocate=True, relocate_to=["   ", " Calgary, AB "])
    assert r.status_code == 200 and r.json()["preferences"]["relocate_to"] == ["Calgary, AB"]


@pytest.mark.parametrize("fact", [
    {"kind": "skill", "value": "   "},
    {"kind": "skill", "value": "\t\n"},
    {"kind": "skill", "value": "SQL", "evidence_quote": "q" * 2001},
])
def test_blank_fact_values_and_huge_quotes_are_422(client, ana, fact):
    assert client.put("/v1/profile", headers=ana, json={"new_facts": [fact]}).status_code == 422


def test_a_fact_patch_cannot_blank_the_value_or_grow_the_quote(client, ana):
    r = client.put("/v1/profile", headers=ana, json={"new_facts": [{"kind": "skill", "value": "Zig"}]})
    fact = next(f for f in r.json()["facts"] if f["value"] == "Zig")
    assert client.patch(f"/v1/profile/facts/{fact['id']}", headers=ana, json={"value": "  "}).status_code == 422
    big = client.patch(f"/v1/profile/facts/{fact['id']}", headers=ana, json={"evidence_quote": "q" * 2001})
    assert big.status_code == 422
    ok = client.patch(f"/v1/profile/facts/{fact['id']}", headers=ana, json={"evidence_quote": "q" * 2000})
    assert ok.status_code == 200


def test_the_same_feedback_twice_is_one_row_with_the_latest_vote(client, ana, seeded):
    body = {"target_type": "match", "target_id": pid(seeded, "fx-005"), "value": 1}
    first = client.post("/v1/feedback", headers=ana, json=body)
    again = client.post("/v1/feedback", headers=ana, json=body)
    changed = client.post("/v1/feedback", headers=ana, json={**body, "value": -1, "comment": "not for me"})
    assert first.status_code == again.status_code == changed.status_code == 201
    assert first.json()["id"] == again.json()["id"] == changed.json()["id"]
    seeded.expire_all()
    rows = seeded.scalars(select(Feedback).where(Feedback.target_id == body["target_id"])).all()
    assert [(r.value, r.comment) for r in rows] == [(-1, "not for me")]
    other = client.post("/v1/feedback", headers=ana, json={**body, "target_id": pid(seeded, "fx-006")})
    assert other.json()["id"] != first.json()["id"]
    assert seeded.scalar(select(func.count()).select_from(Feedback)) == 2


# ------------------------------------------------------------------ 5. a long DOCX
def test_a_docx_longer_than_the_model_reads_gets_cv_too_long(client, ana):
    """60,000+ characters used to be "longer than 20 pages" (an estimate); now it is the same answer as a PDF."""
    line = "built a data pipeline with SQL and Python for a reporting team."
    text = "\n".join(f"Project {i}: {line}" for i in range(1000))
    assert len(text) > 63_000  # 21+ "pages" at the old 3,000-characters-a-page estimate
    r = client.post("/v1/profile/cv", headers=ana, files={"file": ("cv.docx", render_docx(text), DOCX_MIME)})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "cv_too_long"


# ------------------------------------------------------------------ 7. robots.txt cache key
def test_robots_txt_is_read_once_for_a_host_written_two_ways():
    from tests.unit.test_discovery import make_web

    web, _ = make_web({"https://site.example/robots.txt": (200, "User-agent: *\nDisallow: /private"),
                       "https://site.example/jobs": (200, "x")})
    assert web.allowed_by_robots("https://Site.Example./jobs")
    assert web.allowed_by_robots("https://site.example/jobs")
    assert not web.allowed_by_robots("https://SITE.example./private")
    assert web.transport.sent.count("https://site.example/robots.txt") == 1
    assert list(web._robots) == ["site.example"]
