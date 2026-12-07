"""Auth failures and tenant isolation (PR 1): bad tokens, wrong audience, demo switch, isolation between users."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from backend.app import auth as auth_module
from backend.app.config import get_settings
from backend.app.models import Fact, User
from tests.conftest import login


def _token_for(user_id: int, *, expires_in: timedelta, secret: str | None = None) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "iat": now, "exp": now + expires_in}
    return jwt.encode(payload, secret or get_settings().JWT_SECRET, algorithm="HS256")


def _user_id(session, email: str) -> int:
    return session.scalar(select(User.id).where(User.email == email))


# ------------------------------------------------------------------ session tokens

def test_expired_token_is_rejected(client, seeded):
    uid = _user_id(seeded, "ana.demo@example.com")
    expired = _token_for(uid, expires_in=-timedelta(minutes=1))
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and r.json()["code"] == "unauthorized"


def test_token_signed_with_another_secret_is_rejected(client, seeded):
    uid = _user_id(seeded, "ana.demo@example.com")
    forged = _token_for(uid, expires_in=timedelta(hours=1), secret="a-different-secret-that-is-long-enough")
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_token_for_a_deleted_user_is_rejected(client, seeded):
    valid = _token_for(999_999, expires_in=timedelta(hours=1))
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {valid}"})
    assert r.status_code == 401 and r.json()["code"] == "unauthorized"


def test_session_token_lasts_twelve_hours(seeded):
    uid = _user_id(seeded, "ana.demo@example.com")
    user = seeded.get(User, uid)
    payload = jwt.decode(auth_module.create_token(user), get_settings().JWT_SECRET, algorithms=["HS256"])
    assert payload["exp"] - payload["iat"] == 12 * 60 * 60


# ------------------------------------------------------------------ Google ID tokens

def test_google_token_with_wrong_audience_is_rejected(client, monkeypatch):
    """The real verifier checks the audience; here we make it raise the error it raises for a wrong audience."""
    from google.oauth2 import id_token

    def wrong_audience(token, request, audience):
        assert audience == get_settings().GOOGLE_CLIENT_ID  # we must pass our own client id
        raise ValueError("Token has wrong audience")

    monkeypatch.setattr(id_token, "verify_oauth2_token", wrong_audience)
    r = client.post("/v1/auth/google", json={"id_token": "a-google-id-token-long-enough"})
    assert r.status_code == 401 and r.json()["code"] == "invalid_google_token"


def test_google_login_refuses_unverified_email(client, monkeypatch):
    """Only Google's library is faked here, so our own email_verified check still runs."""
    from google.oauth2 import id_token

    def google_says_unverified(token, request, audience):
        return {"sub": "42", "email": "someone@example.com", "email_verified": False}

    monkeypatch.setattr(id_token, "verify_oauth2_token", google_says_unverified)
    r = client.post("/v1/auth/google", json={"id_token": "a-google-id-token-long-enough"})
    assert r.status_code == 401 and r.json()["code"] == "email_not_verified"


def test_google_login_without_client_id_says_so(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(Exception) as exc:
            auth_module.verify_google_id_token("x")
        assert getattr(exc.value, "code", None) == "google_disabled"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


# ------------------------------------------------------------------ demo login switch

def test_demo_login_is_refused_when_switched_off(client, monkeypatch):
    monkeypatch.setenv("DEMO_LOGIN", "false")
    get_settings.cache_clear()
    try:
        r = client.post("/v1/auth/demo", json={"user": "ana"})
        assert r.status_code == 403 and r.json()["code"] == "demo_disabled"
        assert client.get("/v1/auth/config").json()["demo_login"] is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


# ------------------------------------------------------------------ tenant isolation

def test_user_b_cannot_edit_or_delete_user_a_fact(client, seeded):
    ana = login(client, "ana")
    ben = login(client, "ben")
    ben_fact_id = seeded.scalar(
        select(Fact.id).join(User).where(User.email == "ben.demo@example.com").limit(1)
    )
    assert ben_fact_id is not None

    # Ana asks for Ben's fact: it must look like it does not exist, not reveal it.
    r = client.patch(f"/v1/profile/facts/{ben_fact_id}", json={"value": "hacked"}, headers=ana)
    assert r.status_code == 404
    r = client.delete(f"/v1/profile/facts/{ben_fact_id}", headers=ana)
    assert r.status_code == 404

    # Ben's fact is untouched.
    seeded.expire_all()
    assert seeded.get(Fact, ben_fact_id).value != "hacked"
    assert client.get("/v1/profile", headers=ben).status_code == 200


def test_profile_lists_only_the_callers_facts(client, seeded, ana, ben):
    """Compare fact ids, not values: two people can both have 'bachelor' or 'english'."""
    ana_ids = {f["id"] for f in client.get("/v1/profile", headers=ana).json()["facts"]}
    ben_ids = {f["id"] for f in client.get("/v1/profile", headers=ben).json()["facts"]}
    assert ana_ids and ben_ids
    assert not (ana_ids & ben_ids)
    owners = set(seeded.scalars(select(Fact.user_id).where(Fact.id.in_(ana_ids))))
    assert owners == {_user_id(seeded, "ana.demo@example.com")}
