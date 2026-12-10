"""Self-service deletion: DELETE /v1/me/data keeps the login, DELETE /v1/me removes the account too.

The subject is a password account (a real sign-in that must keep working) filled with a row in every user-owned
table; Ana and Ben stand for "other users" whose rows must not move, and for the shared demo accounts."""

import io
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app import ratelimit
from backend.app.config import get_settings
from backend.app.db import Base
from backend.app.models import (
    AgentRun,
    Application,
    ApplicationEvent,
    Fact,
    FactEmbedding,
    Feedback,
    Match,
    Posting,
    PostingChunk,
    RerankCache,
    SuggestedTitle,
    User,
)
from backend.app.services import account, ranking
from tests.conftest import login

PASSWORD = "correct horse battery"
CONFIRM = {"confirm": "DELETE"}


@pytest.fixture
def password_on(monkeypatch):
    monkeypatch.setenv("PASSWORD_LOGIN", "true")
    get_settings.cache_clear()
    ratelimit.reset()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def _pdf() -> bytes:
    from backend.app.services.demo_data import render_pdf

    return render_pdf("Alex Doe\nData analyst. Skills: SQL, Python.\n" * 5)


def _register(client, email="wipe.me@example.com") -> tuple[int, dict]:
    r = client.post("/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": "Wipe Me"})
    assert r.status_code == 201, r.text
    return r.json()["user"]["id"], {"Authorization": f"Bearer {r.json()['access_token']}"}


def _fill(client, session, headers, user_id) -> None:
    """A CV upload through the API (document, file on disk, facts, embeddings), then a row in every other table."""
    files = {"file": ("cv.pdf", io.BytesIO(_pdf()), "application/pdf")}
    assert client.post("/v1/profile/cv", headers=headers, files=files).status_code == 201
    assert client.put("/v1/profile", headers=headers,
                      json={"preferences": {"target_titles": ["Data Analyst"]}}).status_code == 200
    posting = session.scalars(select(Posting).where(Posting.scope == "public")).first()
    private = Posting(scope="private", owner_user_id=user_id, source="user", source_id="p1", title="Mine",
                      company="Acme", content_hash="h" * 64)
    session.add(private)
    session.flush()
    session.add(PostingChunk(posting_id=private.id, idx=0, text="chunk"))
    app = Application(user_id=user_id, posting_id=posting.id, status="saved")
    session.add(app)
    session.flush()
    session.add_all([
        ApplicationEvent(application_id=app.id, to_status="saved"),
        SuggestedTitle(user_id=user_id, title="Analyst", title_key="analyst", source="taxonomy"),
        RerankCache(user_id=user_id, profile_hash="a", content_hash="b", prompt_version="1", model="m"),
        Feedback(user_id=user_id, target_type="match", target_id=1, value=1),
        AgentRun(user_id=user_id, question="q", prompt_version="1", provider="fake", model="m"),
    ])
    if not session.scalar(select(func.count()).select_from(Match).where(Match.user_id == user_id)):
        session.add(Match(user_id=user_id, posting_id=posting.id, result={}, scorer_version="v", profile_hash="x"))
    fact = session.scalars(select(Fact).where(Fact.user_id == user_id)).first()
    if not session.get(FactEmbedding, fact.id):
        session.add(FactEmbedding(fact_id=fact.id, user_id=user_id, embedding=[0.1] * 384))
    session.commit()


def _owned_rows(session, user_id) -> dict[str, int]:
    """Rows of the user in every table that has a user column, read from the models (not from a fixed list)."""
    counts = {}
    for t in Base.metadata.sorted_tables:
        col = next((c for c in ("user_id", "owner_user_id") if c in t.c), None)
        if col is not None:
            counts[t.name] = session.scalar(select(func.count()).select_from(t).where(t.c[col] == user_id)) or 0
    return counts


def _everything(session) -> dict[str, int]:
    return {t.name: session.scalar(select(func.count()).select_from(t)) or 0 for t in Base.metadata.sorted_tables}


def _delete(client, path, headers, body=CONFIRM):
    return client.request("DELETE", path, headers=headers, json=body)


def test_the_user_tables_are_discovered_from_the_models():
    names = set(account.owned_table_names())
    assert {"cv_documents", "facts", "fact_embeddings", "matches", "suggested_titles", "rerank_cache",
            "preferences", "applications", "application_events", "feedback", "agent_runs", "postings",
            "posting_chunks"} <= names
    assert not names & {"users", "embedding_cache", "llm_calls", "ingest_runs", "eval_runs"}
    # children before parents
    order = account.owned_table_names()
    assert order.index("application_events") < order.index("applications")
    assert order.index("fact_embeddings") < order.index("facts")
    assert order.index("posting_chunks") < order.index("postings")


def test_delete_data_clears_everything_but_keeps_the_login(client, session, password_on):
    user_id, h = _register(client)
    _fill(client, session, h, user_id)
    before = _owned_rows(session, user_id)
    assert all(before[t] > 0 for t in ("cv_documents", "facts", "fact_embeddings", "matches", "preferences",
                                       "suggested_titles", "rerank_cache", "applications", "feedback",
                                       "agent_runs", "postings")), {k: v for k, v in before.items() if not v}
    folder = Path(get_settings().path(get_settings().FILE_STORE_DIR)) / str(user_id)
    assert folder.is_dir() and any(folder.iterdir())
    ana = login(client, "ana")
    others = _owned_rows(session, session.scalar(select(User.id).where(User.email.like("ana%"))))
    shared = {k: v for k, v in _everything(session).items() if k in ("embedding_cache", "llm_calls")}

    r = _delete(client, "/v1/me/data", h)
    assert r.status_code == 204, r.text

    session.expire_all()
    assert not any(_owned_rows(session, user_id).values())
    assert not folder.exists()
    # the account and its password survive
    assert session.get(User, user_id) is not None
    login_again = client.post("/v1/auth/login", json={"email": "wipe.me@example.com", "password": PASSWORD})
    assert login_again.status_code == 200
    assert client.get("/v1/me", headers=h).status_code == 200  # the old token still works too
    # fresh-account behaviour: no facts, no preferences, nothing to rank
    p = client.get("/v1/profile", headers=h).json()
    assert p["facts"] == [] and p["preferences"]["onboarded_at"] is None
    assert client.get("/v1/jobs/ranking-status", headers=h).json()["state"] == "idle"
    # other users and shared tables are untouched
    assert _owned_rows(session, session.scalar(select(User.id).where(User.email.like("ana%")))) == others
    assert client.get("/v1/profile", headers=ana).json()["facts"]
    assert {k: v for k, v in _everything(session).items() if k in shared} == shared
    # public postings stay for everyone
    assert session.scalar(select(func.count()).select_from(Posting).where(Posting.scope == "public")) > 0
    # and a second wipe of an empty account is fine
    assert _delete(client, "/v1/me/data", h).status_code == 204


def test_delete_data_stops_the_running_ranking_state(client, session, password_on):
    user_id, h = _register(client)
    ranking._fresh[user_id] = ("stamp",)
    ranking._jobs[user_id] = ranking._Job()
    job = ranking._jobs[user_id]
    assert _delete(client, "/v1/me/data", h).status_code == 204
    assert job.cancel.is_set() and user_id not in ranking._jobs and user_id not in ranking._fresh


def test_delete_account_removes_the_user_and_the_token_stops_working(client, session, password_on):
    user_id, h = _register(client)
    _fill(client, session, h, user_id)
    ben_rows = _owned_rows(session, session.scalar(select(User.id).where(User.email.like("ben%"))))

    assert _delete(client, "/v1/me", h).status_code == 204

    session.expire_all()
    assert session.get(User, user_id) is None
    assert not any(_owned_rows(session, user_id).values())
    assert client.get("/v1/me", headers=h).status_code == 401
    assert client.post("/v1/auth/login",
                       json={"email": "wipe.me@example.com", "password": PASSWORD}).status_code == 401
    assert _owned_rows(session, session.scalar(select(User.id).where(User.email.like("ben%")))) == ben_rows


@pytest.mark.parametrize("path", ["/v1/me/data", "/v1/me"])
@pytest.mark.parametrize("body", [None, {}, {"confirm": "delete"}, {"confirm": "yes"}])
def test_a_confirmation_is_required(client, session, password_on, path, body):
    user_id, h = _register(client)
    _fill(client, session, h, user_id)
    r = client.request("DELETE", path, headers=h, **({} if body is None else {"json": body}))
    assert r.status_code == 400 and r.json()["code"] == "confirmation_required"
    session.expire_all()
    assert session.get(User, user_id) is not None and _owned_rows(session, user_id)["facts"] > 0


@pytest.mark.parametrize("path", ["/v1/me/data", "/v1/me"])
def test_signing_in_is_required(client, path):
    assert _delete(client, path, {}).status_code == 401
    assert _delete(client, path, {"Authorization": "Bearer nope"}).status_code == 401


@pytest.mark.parametrize("path", ["/v1/me/data", "/v1/me"])
@pytest.mark.parametrize("who", ["ana", "ben"])
def test_the_shared_demo_accounts_cannot_be_deleted(client, session, path, who):
    h = login(client, who)
    user_id = session.scalar(select(User.id).where(User.email.like(f"{who}%")))
    before = _owned_rows(session, user_id)
    r = _delete(client, path, h)
    assert r.status_code == 403 and r.json()["code"] == "demo_account_protected"
    session.expire_all()
    assert session.get(User, user_id) is not None and _owned_rows(session, user_id) == before


def test_a_guest_can_delete_their_own_account(client, session):
    h = login(client, "new")
    user_id = client.get("/v1/me", headers=h).json()["id"]
    assert _delete(client, "/v1/me/data", h).status_code == 204
    assert _delete(client, "/v1/me", h).status_code == 204
    session.expire_all()
    assert session.get(User, user_id) is None


def test_the_audit_line_names_the_user_id_only(client, session, password_on, capfd):
    user_id, h = _register(client, "audit.me@example.com")
    _delete(client, "/v1/me/data", h)
    out = capfd.readouterr()
    text = out.out + out.err
    assert "account.data_deleted" in text and "audit.me@example.com" not in text
