"""Private public test: invite list, demo login switched off, rate limits on AI routes, no-key fallback."""

import pytest

from ai.llm import FakeProvider, make_provider
from backend.app import auth as auth_module
from backend.app import ratelimit
from backend.app.config import get_settings
from backend.app.errors import AppError
from tests.conftest import login

_n = 0


def job() -> dict:
    """A different pasted posting each call (the same text twice in one second collides on source_id)."""
    global _n
    _n += 1
    return {"text": f"Junior Data Analyst {_n} - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
                    "- Experience with Power BI\n\nSalary: $60,000 - $70,000 per year."}


@pytest.fixture
def settings_env(monkeypatch):
    """Set env vars for one test; the settings cache and the rate counters are reset around it."""
    def apply(**values):
        for k, v in values.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
    ratelimit.reset()
    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def _google_as(monkeypatch, email):
    monkeypatch.setattr(auth_module, "verify_google_id_token", lambda token: {
        "sub": "sub-" + email, "email": email, "email_verified": True, "name": "Tester"})


def test_email_allowed_matches_emails_and_domains(settings_env):
    settings_env(ALLOWED_EMAILS=" Friend@Example.com, @lambton.ca ")
    s = get_settings()
    assert s.email_allowed("friend@example.com") and s.email_allowed("someone@LAMBTON.ca")
    assert not s.email_allowed("stranger@example.com") and not s.email_allowed("x@notlambton.ca")
    settings_env(ALLOWED_EMAILS="")
    assert get_settings().email_allowed("anyone@anywhere.org")


def test_invite_list_blocks_google_sign_in(client, monkeypatch, settings_env):
    settings_env(ALLOWED_EMAILS="invited@example.com")
    _google_as(monkeypatch, "stranger@example.com")
    r = client.post("/v1/auth/google", json={"id_token": "a-google-id-token"})
    assert r.status_code == 403 and r.json()["code"] == "not_invited"

    _google_as(monkeypatch, "Invited@example.com")
    r = client.post("/v1/auth/google", json={"id_token": "a-google-id-token"})
    assert r.status_code == 200, r.text


def test_removing_someone_from_the_list_signs_them_out(client, monkeypatch, settings_env):
    _google_as(monkeypatch, "was.invited@example.com")
    token = client.post("/v1/auth/google", json={"id_token": "a-google-id-token"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/v1/me", headers=headers).status_code == 200
    settings_env(ALLOWED_EMAILS="someone.else@example.com")
    r = client.get("/v1/me", headers=headers)
    assert r.status_code == 401 and r.json()["code"] == "not_invited"


def test_demo_login_off_rejects_new_and_existing_demo_sessions(client, ana, settings_env):
    settings_env(DEMO_LOGIN="false")
    assert client.post("/v1/auth/demo", json={"user": "ana"}).status_code == 403
    assert client.get("/v1/auth/config").json()["demo_login"] is False
    assert client.get("/v1/me", headers=ana).status_code == 401


def test_per_user_hourly_limit_on_ai_routes(client, settings_env):
    settings_env(LLM_RATE_LIMIT_PER_HOUR=2)
    ana, ben = login(client, "ana"), login(client, "ben")
    for _ in range(2):
        assert client.post("/v1/analyze", headers=ana, json=job()).status_code == 201
    r = client.post("/v1/analyze", headers=ana, json=job())
    assert r.status_code == 429 and r.json()["code"] == "rate_limited"
    assert client.post("/v1/agent/ask", headers=ana, json={"question": "What fits me?"}).status_code == 429
    assert client.get("/v1/jobs/feed", headers=ana).status_code == 200  # non-AI routes are not limited
    assert client.post("/v1/analyze", headers=ben, json=job()).status_code == 201  # per user


def test_global_daily_limit_counts_everyone(client, settings_env):
    settings_env(LLM_RATE_LIMIT_GLOBAL_PER_DAY=1)
    ana, ben = login(client, "ana"), login(client, "ben")
    assert client.post("/v1/analyze", headers=ana, json=job()).status_code == 201
    assert client.post("/v1/analyze", headers=ben, json=job()).status_code == 429


def test_window_slides(settings_env):
    settings_env(LLM_RATE_LIMIT_PER_HOUR=1)

    class U:
        id = 99

    ratelimit.check_llm_quota(U, now=1000.0)
    with pytest.raises(AppError, match="this hour"):
        ratelimit.check_llm_quota(U, now=1000.0 + 3599)
    ratelimit.check_llm_quota(U, now=1000.0 + 3601)  # the first call left the window


def test_openai_compat_without_key_falls_back_to_fake_only_when_asked(settings_env):
    settings_env(LLM_API_KEY="", LLM_BASE_URL="https://example.invalid/v1", LLM_MODEL="cheap-model",
                 LLM_FAKE_WITHOUT_KEY="true")
    assert isinstance(make_provider("openai_compat"), FakeProvider)
    settings_env(LLM_FAKE_WITHOUT_KEY="false")
    assert not isinstance(make_provider("openai_compat"), FakeProvider)
