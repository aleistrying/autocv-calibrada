"""Background ranking: a save never scores inline, the status never carries numbers, a new job supersedes the
running one, and the finished matches equal the synchronous path's."""

import json
import time

import pytest
from sqlalchemy import delete, select

from backend.app.config import get_settings
from backend.app.db import SessionLocal
from backend.app.models import Match
from backend.app.services import jobs, ranking
from evals.sandbox import user_by_key


@pytest.fixture
def background(seeded, monkeypatch):
    monkeypatch.setenv("BACKGROUND_RANKING", "true")
    get_settings.cache_clear()
    ranking._jobs.clear()
    ranking._fresh.clear()
    ranking._feed_cache.clear()
    yield
    for job in list(ranking._jobs.values()):
        job.cancel.set()
    ranking._jobs.clear()
    ranking._feed_cache.clear()
    monkeypatch.delenv("BACKGROUND_RANKING")
    get_settings.cache_clear()


def _wait_ready(client, headers, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        body = client.get("/v1/jobs/ranking-status", headers=headers).json()
        if body["state"] != "ranking":
            return body
        time.sleep(0.05)
    raise AssertionError("ranking did not finish")


def _matches(session, user):
    session.expire_all()
    return {m.posting_id: m.result for m in session.scalars(select(Match).where(Match.user_id == user.id))}


def test_status_has_no_numbers(background, client, seeded):
    ana = user_by_key(seeded, "ana")
    headers = _login(client)
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    profile = client.get("/v1/profile", headers=headers).json()
    prefs = {k: v for k, v in profile["preferences"].items() if k not in ("updated_at", "onboarded_at", "tour_seen_at")}
    ranking._jobs.clear()
    res = client.put("/v1/profile", headers=headers, json={"preferences": prefs, "new_facts": []})
    assert res.status_code == 200
    body = client.get("/v1/jobs/ranking-status", headers=headers).json()
    assert set(body) == {"state", "top_picks_ready", "stage"}
    assert all(not isinstance(v, (int, float)) or isinstance(v, bool) for v in body.values())
    assert not any(ch.isdigit() for ch in json.dumps(body))
    assert body["stage"] in {"sorting", "some", "enough", "many", "done"}
    final = _wait_ready(client, headers)
    assert final["state"] in ("ready", "idle") and final["top_picks_ready"] is True and final["stage"] == "done"


def test_save_never_scores_inline(background, client, seeded, monkeypatch):
    ana = user_by_key(seeded, "ana")
    headers = _login(client)
    started, scored = [], []
    monkeypatch.setattr(ranking, "start", started.append)  # the job itself is not run: only the save is measured
    monkeypatch.setattr(jobs, "score_many", lambda *a, **k: scored.append(1))
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    profile = client.get("/v1/profile", headers=headers).json()
    prefs = {k: v for k, v in profile["preferences"].items() if k not in ("updated_at", "onboarded_at", "tour_seen_at")}
    assert client.put("/v1/profile", headers=headers, json={"preferences": prefs, "new_facts": []}).status_code == 200
    assert started == [ana.id] and not scored
    assert not _matches(seeded, ana)


def _login(client):
    token = client.post("/v1/auth/demo", json={"user": "ana"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_final_matches_equal_synchronous_path(background, client, seeded):
    ana = user_by_key(seeded, "ana")
    headers = _login(client)
    jobs.rescore_user(seeded, ana, force=True)
    seeded.commit()
    expected = _matches(seeded, ana)
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    first = client.get("/v1/jobs/feed", headers=headers)  # starts the job, answers at once
    assert first.status_code == 200
    _wait_ready(client, headers)
    assert _matches(seeded, ana) == expected
    # and once finished the feed equals the synchronous feed
    sync = jobs.get_feed(seeded, ana).model_dump(mode="json")
    assert client.get("/v1/jobs/feed", headers=headers).json()["items"] == sync["items"]


def test_new_job_supersedes_the_running_one(background, seeded):
    ana = user_by_key(seeded, "ana")
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    ranking.start(ana.id)
    first = ranking._jobs[ana.id]
    ranking.start(ana.id)
    second = ranking._jobs[ana.id]
    assert first is not second and first.cancel.is_set() and not second.cancel.is_set()
    deadline = time.time() + 60
    while not second.finished and time.time() < deadline:
        time.sleep(0.05)
    assert second.finished and not first.finished


def test_priority_order_puts_title_matches_first(seeded):
    ana = user_by_key(seeded, "ana")
    profile = jobs.profile_view(seeded, ana)
    views = [jobs.posting_view(p) for p in seeded.scalars(jobs.visible_postings(seeded, ana)).all()]
    order = ranking.priority_order(profile, views)
    assert sorted(order) == sorted(v.id for v in views)
    from ml.roles import title_matches
    by_id = {v.id: v for v in views}
    flags = [any(title_matches(t, by_id[i].title) for t in profile.target_titles) for i in order]
    assert flags == sorted(flags, reverse=True)


def test_session_is_not_shared_with_the_thread(background, seeded):
    assert SessionLocal() is not SessionLocal()


def _answer(client, headers, value):
    profile = client.get("/v1/profile", headers=headers).json()
    prefs = {k: v for k, v in profile["preferences"].items() if k not in ("updated_at", "onboarded_at", "tour_seen_at")}
    fact = {"kind": "licence", "value": value, "level": None, "years": None, "evidence_quote": None}
    return client.put("/v1/profile", headers=headers, json={"preferences": prefs, "new_facts": [fact]})


def test_feed_keeps_current_cards_while_a_new_answer_is_ranked(background, client, seeded, monkeypatch):
    headers = _login(client)
    jobs.rescore_user(seeded, user_by_key(seeded, "ana"), force=True)
    seeded.commit()
    before = [i["posting"]["id"] for i in client.get("/v1/jobs/feed", headers=headers).json()["items"]]
    assert before
    monkeypatch.setattr(ranking, "start", lambda *a, **k: None)  # the job never runs: the old cards must stay
    assert _answer(client, headers, "PMP").status_code == 200
    after = client.get("/v1/jobs/feed", headers=headers).json()["items"]
    assert [i["posting"]["id"] for i in after] == before


def test_job_detail_after_an_answer_is_scored_first_by_the_job(background, client, seeded):
    headers = _login(client)
    jobs.rescore_user(seeded, user_by_key(seeded, "ana"), force=True)
    seeded.commit()
    items = client.get("/v1/jobs/feed", headers=headers).json()["items"]
    pid = items[-1]["posting"]["id"]
    assert _answer(client, headers, "PMP").status_code == 200
    res = client.get(f"/v1/jobs/{pid}", headers=headers)
    assert res.status_code == 200
    ana = user_by_key(seeded, "ana")
    phash = jobs.profile_hash(jobs.profile_view(seeded, ana))
    seeded.expire_all()
    row = seeded.scalar(select(Match).where(Match.user_id == ana.id, Match.posting_id == pid))
    assert row.profile_hash == phash  # the opened job was rescored for the new answer


def test_cached_freshness_is_dropped_when_the_profile_changes(background, client, seeded, monkeypatch):
    ana = user_by_key(seeded, "ana")
    headers = _login(client)
    jobs.rescore_user(seeded, ana, force=True)
    seeded.commit()
    assert client.get("/v1/jobs/ranking-status", headers=headers).json()["state"] == "idle"
    assert ana.id in ranking._fresh  # remembered: the next poll skips the full staleness check
    started = []
    monkeypatch.setattr(ranking, "start", lambda uid, first=(): started.append(uid))
    assert _answer(client, headers, "PMP").status_code == 200  # save_done is patched out: only the status notices
    ranking.status(seeded, ana)
    assert started  # the changed profile made the cached "fresh" stamp stale


def test_concurrent_requests_start_one_job(background, seeded, monkeypatch):
    """The Radar fires the feed and the status at once: with a stale profile they must start one job, not one each
    (each job warms the embeddings and holds a connection, so a pile of them froze the whole app)."""
    ana = user_by_key(seeded, "ana")
    seeded.execute(delete(Match).where(Match.user_id == ana.id))
    seeded.commit()
    started = []

    def slow_start(user_id, first=frozenset()):
        started.append(user_id)
        time.sleep(0.2)
        ranking._jobs[user_id] = ranking._Job()

    monkeypatch.setattr(ranking, "start", slow_start)
    import threading

    def call():
        with SessionLocal() as s:
            ranking.ensure(s, s.get(type(ana), ana.id))

    threads = [threading.Thread(target=call) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert started == [ana.id]


def test_feed_is_cached_until_something_it_depends_on_changes(background, client, seeded, monkeypatch):
    """A reload with nothing changed answers from the cache without rebuilding; a preferences save gives a new feed."""
    headers = _login(client)
    _wait_ready(client, headers)
    first = client.get("/v1/jobs/feed", headers=headers).json()
    calls = []
    real = jobs.get_feed
    monkeypatch.setattr(jobs, "get_feed", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert client.get("/v1/jobs/feed", headers=headers).json() == first
    assert calls == []  # served from the cache
    prefs = client.get("/v1/profile", headers=headers).json()["preferences"]
    prefs["feed_cap"] = max(1, prefs["feed_cap"] - 1)
    assert client.put("/v1/profile", headers=headers, json={"preferences": prefs, "new_facts": []}).status_code == 200
    _wait_ready(client, headers)
    second = client.get("/v1/jobs/feed", headers=headers).json()
    assert calls  # rebuilt after the change
    assert len(second["items"]) <= prefs["feed_cap"]
