"""Email + password sign-in (PASSWORD_LOGIN) and the "New user (demo)" guest account.

Password accounts are real (non-demo) users: the invite list applies to them, and turning PASSWORD_LOGIN off
signs them out like DEMO_LOGIN does for demo users. Guests are fresh synthetic demo users with no CV, so the
first-run path (empty Radar, CV upload, onboarding) can be shown without touching Ana or Ben.
"""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import func, select

from backend.app import auth as auth_module
from backend.app import ratelimit
from backend.app.config import get_settings
from backend.app.models import Fact, User

PASSWORD = "correct horse battery"


@pytest.fixture
def password_on(monkeypatch):
    monkeypatch.setenv("PASSWORD_LOGIN", "true")
    get_settings.cache_clear()
    ratelimit.reset()  # failed-login counters live in process memory
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def _env(monkeypatch, **values):
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


def _register(client, email="new.person@example.com", password=PASSWORD, name="New Person"):
    return client.post("/v1/auth/register", json={"email": email, "password": password, "display_name": name})


def _bearer(r) -> dict:
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ------------------------------------------------------------------ hashing

def test_password_hash_is_salted_and_verifies():
    a, b = auth_module.hash_password(PASSWORD), auth_module.hash_password(PASSWORD)
    assert a != b and PASSWORD not in a  # a random salt per hash, never the password itself
    assert auth_module.verify_password(PASSWORD, a)
    assert not auth_module.verify_password("wrong password!", a)
    assert not auth_module.verify_password(PASSWORD, "not-a-hash")


# ------------------------------------------------------------------ config

def test_config_reports_the_password_switch(client, password_on):
    assert client.get("/v1/auth/config").json()["password_login"] is True


def test_password_login_is_off_by_default(client):
    assert client.get("/v1/auth/config").json()["password_login"] is False
    r = _register(client)
    assert r.status_code == 403 and r.json()["code"] == "password_disabled"
    r = client.post("/v1/auth/login", json={"email": "x@example.com", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "password_disabled"


# ------------------------------------------------------------------ register + login

def test_register_creates_a_real_user_and_signs_in(client, seeded, password_on):
    r = _register(client, email="New.Person@Example.com")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["email"] == "new.person@example.com"  # stored lower-case
    assert body["user"]["auth_provider"] == "password" and body["user"]["is_demo"] is False
    assert "password" not in r.text.lower().replace('"auth_provider":"password"', "")
    me = client.get("/v1/me", headers=_bearer(r))
    assert me.status_code == 200 and me.json()["display_name"] == "New Person"
    stored = seeded.scalar(select(User).where(User.email == "new.person@example.com"))
    assert stored.password_hash and PASSWORD not in stored.password_hash


def test_register_without_a_name_uses_the_email_name(client, password_on):
    r = client.post("/v1/auth/register", json={"email": "sam@example.com", "password": PASSWORD})
    assert r.status_code == 201 and r.json()["user"]["display_name"] == "sam"


def test_register_refuses_a_taken_email(client, password_on):
    assert _register(client).status_code == 201
    r = _register(client, email="NEW.person@example.com")
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


@pytest.mark.parametrize("email,password", [("not-an-email", PASSWORD), ("a@example.com", "short"), ("", PASSWORD)])
def test_register_validates_input(client, password_on, email, password):
    r = _register(client, email=email, password=password)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_login_with_the_right_password(client, password_on):
    _register(client)
    r = client.post("/v1/auth/login", json={"email": "NEW.PERSON@example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["email"] == "new.person@example.com"
    assert client.get("/v1/me", headers=_bearer(r)).status_code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(client, password_on):
    _register(client)
    wrong = client.post("/v1/auth/login", json={"email": "new.person@example.com", "password": "wrong password!"})
    unknown = client.post("/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"
    assert wrong.json()["message"] == unknown.json()["message"]


def test_demo_and_google_accounts_cannot_sign_in_with_a_password(client, seeded, password_on):
    r = client.post("/v1/auth/login", json={"email": "ana.demo@example.com", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["code"] == "invalid_credentials"


def test_repeated_failures_are_slowed_down(client, password_on):
    _register(client)
    for _ in range(10):
        client.post("/v1/auth/login", json={"email": "new.person@example.com", "password": "wrong password!"})
    r = client.post("/v1/auth/login", json={"email": "new.person@example.com", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["code"] == "too_many_attempts"


def test_invite_list_applies_to_password_accounts(client, monkeypatch, password_on):
    _env(monkeypatch, PASSWORD_LOGIN="true", ALLOWED_EMAILS="@lambton.example")
    r = _register(client, email="outsider@example.com")
    assert r.status_code == 403 and r.json()["code"] == "not_invited"
    assert _register(client, email="student@lambton.example").status_code == 201


def test_turning_password_login_off_signs_password_users_out(client, monkeypatch, password_on):
    headers = _bearer(_register(client))
    _env(monkeypatch, PASSWORD_LOGIN="false")
    r = client.get("/v1/me", headers=headers)
    assert r.status_code == 401 and r.json()["code"] == "unauthorized"


def test_google_sign_in_on_a_password_email_drops_the_password(client, seeded, monkeypatch, password_on):
    """Nobody verified the email at registration. Once Google proves who owns it, a password someone else may
    have set for that address must stop working (account pre-hijacking)."""
    from google.oauth2 import id_token

    _register(client, email="owner@example.com")
    monkeypatch.setattr(id_token, "verify_oauth2_token",
                        lambda token, request, audience: {"sub": "g-1", "email": "owner@example.com",
                                                          "email_verified": True, "name": "Owner"})
    assert client.post("/v1/auth/google", json={"id_token": "a-google-id-token-long-enough"}).status_code == 200
    seeded.expire_all()
    assert seeded.scalar(select(User.password_hash).where(User.email == "owner@example.com")) is None
    r = client.post("/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 401


# ------------------------------------------------------------------ "New user (demo)"

def test_new_demo_user_is_fresh_every_time(client, seeded):
    a = client.post("/v1/auth/demo", json={"user": "new"})
    b = client.post("/v1/auth/demo", json={"user": "new"})
    assert a.status_code == b.status_code == 200
    ua, ub = a.json()["user"], b.json()["user"]
    assert ua["id"] != ub["id"]
    assert ua["is_demo"] is True and ua["auth_provider"] == "guest"
    assert ua["email"].endswith(".demo@example.com")  # synthetic, never a real address
    assert seeded.scalar(select(func.count()).select_from(Fact).where(Fact.user_id == ua["id"])) == 0
    profile = client.get("/v1/profile", headers=_bearer(a)).json()
    assert profile["facts"] == [] and profile["preferences"]["onboarded_at"] is None


def test_new_demo_user_needs_demo_login(client, monkeypatch):
    _env(monkeypatch, DEMO_LOGIN="false")
    try:
        r = client.post("/v1/auth/demo", json={"user": "new"})
        assert r.status_code == 403 and r.json()["code"] == "demo_disabled"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def _age_guest(seeded, user_id: int, hours: int) -> None:
    seeded.get(User, user_id).created_at = datetime.now(UTC) - timedelta(hours=hours)
    seeded.commit()


def test_old_guests_are_removed_but_ana_stays(client, seeded):
    old = client.post("/v1/auth/demo", json={"user": "new"}).json()["user"]
    _age_guest(seeded, old["id"], 25)
    ana = seeded.scalar(select(User).where(User.email == "ana.demo@example.com"))
    ana.created_at = datetime.now(UTC) - timedelta(days=30)
    seeded.commit()
    client.post("/v1/auth/demo", json={"user": "new"})
    seeded.expire_all()
    # By email: SQLite may hand the deleted guest's id to the next account.
    assert seeded.scalar(select(User).where(User.email == old["email"])) is None
    assert seeded.scalar(select(User).where(User.email == "ana.demo@example.com")) is not None


def test_a_deleted_guests_token_does_not_open_the_next_account(client, seeded):
    """The token only names a user id; if the database reuses that id, the old token must not sign in as the
    new account. A token issued before the account existed is refused."""
    first = client.post("/v1/auth/demo", json={"user": "new"})
    _age_guest(seeded, first.json()["user"]["id"], 25)
    # Back-date the old token too: it was issued when that guest signed in, a day ago.
    payload = jwt.decode(first.json()["access_token"], get_settings().JWT_SECRET, algorithms=["HS256"])
    payload["iat"] -= 25 * 3600
    old_headers = {"Authorization": "Bearer " + jwt.encode(payload, get_settings().JWT_SECRET, algorithm="HS256")}
    second = client.post("/v1/auth/demo", json={"user": "new"})
    assert client.get("/v1/me", headers=_bearer(second)).status_code == 200
    # SQLite reuses the deleted guest's id; PostgreSQL sequences never do. Either way the old token must fail.
    if seeded.get_bind().dialect.name == "sqlite":
        assert second.json()["user"]["id"] == first.json()["user"]["id"]  # the id really was reused
    assert client.get("/v1/me", headers=old_headers).status_code == 401  # the old guest is gone
