"""GET /v1/admin/metrics (the Monitoring page) and the one admin rule (auth.is_admin, ADMIN_EMAILS).

Who may read it (admin 200, signed-in non-admin 404/403, anonymous 401), that a listed email is an admin from its
first sign-up or sign-in, and that the numbers equal what was seeded: postings, matches, applications, llm_calls
with a priced model, eval runs, and the in-process request and guardrail counters.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from backend.app import metrics, ratelimit
from backend.app.config import get_settings
from backend.app.models import Application, EvalRunRow, LLMCall, Match, Posting, User
from backend.app.services import monitoring
from ml.score import DEFAULT_THRESHOLDS

ANA = "ana.demo@example.com"
PASSWORD = "correct horse battery"


@pytest.fixture
def env(monkeypatch):
    """Set env vars for one test; settings, rate counters, metric counters and the snapshot cache reset around it."""
    def apply(**values):
        for k, v in values.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
        monitoring.clear_cache()
    ratelimit.reset()
    metrics.reset()
    monitoring.clear_cache()
    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()
    monitoring.clear_cache()


def _get(client, headers):
    monitoring.clear_cache()
    return client.get("/v1/admin/metrics", headers=headers)


# ------------------------------------------------------------------------------------------------- access
def test_anonymous_gets_401(client, env):
    assert client.get("/v1/admin/metrics").status_code == 401


def test_listed_admin_gets_200_and_non_admin_404_without_dev_mode(client, ana, ben, env):
    env(ADMIN_EMAILS=ANA)
    assert _get(client, ana).status_code == 200
    res = _get(client, ben)
    assert res.status_code == 404 and res.json()["code"] == "not_found"  # as if it did not exist


def test_non_admin_gets_403_with_dev_mode_and_a_list(client, ben, env):
    env(ADMIN_EMAILS=ANA, DEV_MODE="true")
    res = _get(client, ben)
    assert res.status_code == 403 and res.json()["code"] == "forbidden"


def test_nobody_is_admin_without_a_list_or_dev_mode(client, ana, env):
    env(ADMIN_EMAILS="")
    assert _get(client, ana).status_code == 404
    assert client.get("/v1/me", headers=ana).json()["is_admin"] is False


# ------------------------------------------------------------------------------------- admin from the list
def test_is_admin_on_me_follows_the_list_at_request_time(client, ana, ben, env):
    env(ADMIN_EMAILS=f"  {ANA.upper()} , someone@else.org")  # case and spaces do not matter
    assert client.get("/v1/me", headers=ana).json()["is_admin"] is True
    assert client.get("/v1/me", headers=ben).json()["is_admin"] is False
    assert client.get("/v1/profile", headers=ana).json()["user"]["is_admin"] is True
    env(ADMIN_EMAILS="someone@else.org")  # dropped from the list: no longer admin, same token
    assert client.get("/v1/me", headers=ana).json()["is_admin"] is False
    assert _get(client, ana).status_code == 404


def test_listed_email_is_admin_from_signup_and_login(client, env):
    env(PASSWORD_LOGIN="true", ADMIN_EMAILS="owner@example.org")
    reg = client.post("/v1/auth/register", json={"email": "Owner@Example.org", "password": PASSWORD,
                                                 "display_name": "Owner"})
    assert reg.status_code == 201 and reg.json()["user"]["is_admin"] is True
    assert _get(client, {"Authorization": f"Bearer {reg.json()['access_token']}"}).status_code == 200
    login = client.post("/v1/auth/login", json={"email": "owner@example.org", "password": PASSWORD})
    assert login.status_code == 200 and login.json()["user"]["is_admin"] is True
    other = client.post("/v1/auth/register", json={"email": "user@example.org", "password": PASSWORD,
                                                   "display_name": "User"})
    assert other.json()["user"]["is_admin"] is False
    assert _get(client, {"Authorization": f"Bearer {other.json()['access_token']}"}).status_code == 404


def test_listed_email_is_admin_on_first_google_sign_in(client, env, monkeypatch):
    from backend.app import auth

    env(ADMIN_EMAILS="owner@example.org")
    monkeypatch.setattr(auth, "verify_google_id_token",
                        lambda _t: {"sub": "g-1", "email": "owner@example.org", "name": "Owner"})
    res = client.post("/v1/auth/google", json={"id_token": "x" * 20})
    assert res.status_code == 200 and res.json()["user"]["is_admin"] is True


def test_admin_flag_is_not_stored(session):
    assert "is_admin" not in User.__table__.columns  # a copied database needs no fix-up: the list decides


# ------------------------------------------------------------------------------------- numbers match the DB
def test_jobs_and_matching_numbers_match_the_seeded_data(client, ana, ben, seeded, env):
    env(ADMIN_EMAILS=ANA)
    ana_id = seeded.scalar(select(User.id).where(User.email == ANA))
    postings = seeded.scalars(select(Posting)).all()
    next(p for p in postings if p.status == "active").status = "gone"
    active = [p for p in postings if p.status == "active"]
    gone = len(postings) - len(active)
    seeded.add_all([Application(user_id=ana_id, posting_id=active[0].id, status="saved"),
                    Application(user_id=ana_id, posting_id=active[1].id, status="applied"),
                    Application(user_id=ana_id, posting_id=active[2].id, status="interview")])
    seeded.commit()

    body = _get(client, ana).json()
    jobs = body["jobs"]
    assert (jobs["total"], jobs["active"], jobs["gone"]) == (len(postings), len(active), gone)
    assert gone >= 1

    assert sum(d["count"] for d in jobs["new_per_day"]) == len(postings)  # all ingested just now
    assert len(jobs["new_per_day"]) == monitoring.NEW_POSTINGS_DAYS
    assert {s["source"]: s["total"] for s in jobs["sources"]} == {"fixture": len(postings)}
    with_must = sum(bool((p.requirements or {}).get("must_skills")) for p in active)
    assert jobs["with_must_have_rate"] == round(with_must / len(active), 4)
    assert jobs["runs"] and jobs["runs"][0]["source"] == "fixture" and jobs["runs"][0]["status"] == "ok"

    m = body["matching"]
    rows = seeded.execute(select(Match.user_id, Match.result).join(Posting, Posting.id == Match.posting_id)
                          .where(Posting.status == "active", Match.user_id == ana_id)).all()
    ana_row = next(u for u in m["users"] if u["user"] == f"user #{ana_id}")
    assert ana_row["matches"] == len(rows)
    assert ana_row["blocked"] == sum(r.result["eligibility"] == "FAIL" for r in rows)
    assert ana_row["strong"] == sum(r.result["eligibility"] != "FAIL" and r.result["fit_label"] == "strong"
                                    for r in rows)
    assert ana_row["unknown"] == sum(r.result["eligibility"] == "UNKNOWN" for r in rows)
    assert ana_row["strong"] + ana_row["possible"] + ana_row["weak"] + ana_row["blocked"] == ana_row["matches"]
    assert (ana_row["saved"], ana_row["applied"]) == (3, 2)
    assert m["overall"]["matches"] == sum(u["matches"] for u in m["users"])
    assert (m["strong_threshold"], m["possible_threshold"]) == (DEFAULT_THRESHOLDS["strong"],
                                                                DEFAULT_THRESHOLDS["possible"])


def test_users_are_anonymised(client, ana, env):
    env(ADMIN_EMAILS=ANA)
    raw = _get(client, ana).text
    assert "ana.demo" not in raw and "Ana" not in raw and "@example.com" not in raw


def test_ai_usage_cost_and_failures_match_llm_calls(client, ana, seeded, env):
    env(ADMIN_EMAILS=ANA)
    now = datetime.now(UTC)
    before = monitoring.ai_metrics(seeded, now)  # the fixture ingest's own (fake) calls
    seeded.add_all([
        LLMCall(purpose="agent", prompt_name="agent_system", prompt_version="v1", provider="bedrock",
                model="amazon.nova-micro-v1:0", input_tokens=1_000_000, output_tokens=500_000, latency_ms=900),
        LLMCall(purpose="agent", prompt_name="agent_system", prompt_version="v1", provider="bedrock",
                model="amazon.nova-micro-v1:0", latency_ms=0, cache_hit=True),
        LLMCall(purpose="extract_job", prompt_name="job_extract", prompt_version="v1", provider="ollama",
                model="qwen3:8b", latency_ms=30000, ok=False, error="ollama: ReadTimeout: timed out"),
        LLMCall(purpose="extract_job", prompt_name="job_extract", prompt_version="v1", provider="ollama",
                model="qwen3:8b", input_tokens=10, output_tokens=5, latency_ms=100, ok=False,
                error="invalid_json: must_skills"),
        LLMCall(purpose="agent", prompt_name="agent_system", prompt_version="v1", provider="bedrock",
                model="amazon.nova-micro-v1:0", input_tokens=5, output_tokens=5, latency_ms=10,
                created_at=now - timedelta(days=30)),  # outside the 7-day window
    ])
    seeded.commit()
    ai = _get(client, ana).json()["ai"]
    assert ai["calls"] == before.calls + 4
    assert ai["provider_calls"] == before.provider_calls + 3
    assert ai["failures"] == before.failures + 2
    assert ai["timeouts"] == before.timeouts + 1 and ai["retries"] == before.retries + 1
    nova = next(r for r in ai["rows"] if r["model"] == "amazon.nova-micro-v1:0")
    assert (nova["calls"], nova["cache_hits"], nova["input_tokens"], nova["output_tokens"]) == (2, 1, 1_000_000,
                                                                                                500_000)
    assert nova["cost_usd"] == pytest.approx(0.035 + 0.07)  # 1M in at $0.035/M + 0.5M out at $0.14/M
    assert ai["cost_usd"] == pytest.approx(before.cost_usd + 0.105) and ai["priced"] is True
    assert sum(d["count"] for d in ai["per_day"]) == ai["calls"]
    assert ai["per_day"][-1]["errors"] >= 2  # today's timeout and invalid-JSON reply

    assert ai["kill_switch"] is False


def test_latest_eval_metrics_come_from_eval_runs(client, ana, seeded, env):
    env(ADMIN_EMAILS=ANA)
    old, new = datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 6, tzinfo=UTC)
    for at, acc in ((old, 0.5), (new, 0.9)):
        seeded.add(EvalRunRow(run_id=f"r{acc}", suite="agent", variant="fake/agent_system.v1", dataset="d",
                              dataset_hash="h", created_at=at, n=20,
                              metrics={"answer_accuracy": acc, "tool_accuracy": 0.95}))
    seeded.add(EvalRunRow(run_id="m", suite="matching", variant="feed_threshold", dataset="d", dataset_hash="h",
                          created_at=new, n=64, metrics={"strong_precision": 0.7143, "strong_recall": 1.0}))
    seeded.commit()
    evals = {(e["suite"], e["metric"]): e for e in _get(client, ana).json()["matching"]["evals"]}
    assert evals[("agent", "answer_accuracy")]["value"] == 0.9 and evals[("agent", "answer_accuracy")]["n"] == 20
    assert evals[("agent", "tool_accuracy")]["value"] == 0.95
    assert evals[("matching", "strong_precision")]["value"] == 0.7143
    assert ("retrieval", "recall_at_5") not in evals  # no run stored: left out, never invented


# --------------------------------------------------------------------------- in-process requests and guardrails
def test_requests_errors_and_guardrail_hits_are_counted(client, ana, ben, env):
    env(ADMIN_EMAILS=ANA, RATE_LIMIT_USER_PER_MIN=3, GUEST_SIGNUP_MAX_TOTAL=7)
    metrics.reset()
    for _ in range(3):
        assert client.get("/v1/me", headers=ben).status_code == 200
    assert client.get("/v1/me", headers=ben).status_code == 429  # 4th in a minute
    assert client.get("/v1/jobs/999999", headers=ana).status_code == 404
    up = client.post("/v1/profile/cv", headers=ana, files={"file": ("cv.pdf", b"", "application/pdf")})
    assert up.status_code == 400 and up.json()["code"] == "empty_file"
    client.get("/health")

    body = _get(client, ana).json()
    s, g = body["service"], body["guardrails"]
    # 3 ok + 1 rate-limited /v1/me, 1 jobs 404, 1 upload 400, 1 /health. The metrics poll itself is not counted.
    assert s["requests"] == 7
    assert s["error_rate_4xx"] == round(3 / 7, 4) and s["error_rate_5xx"] == 0
    routes = {r["group"]: r for r in s["routes"]}
    assert routes["me"]["requests"] == 4 and routes["me"]["errors_4xx"] == 1
    assert routes["jobs"]["errors_4xx"] == 1 and routes["health"]["requests"] == 1
    assert "admin" not in routes
    assert sum(p["requests"] for p in s["per_minute"]) == 7
    assert s["health"] == "ok" and s["scheduler"] == "disabled" and s["db_ms"] >= 0
    assert {h["name"]: h["count"] for h in g["hits"]} == {"req-user": 1}
    assert {h["name"]: h["count"] for h in g["rejected_uploads"]} == {"empty_file": 1}
    assert g["signups_cap"] == 7 and g["signups_used"] == 0


def test_llm_quota_hits_are_counted_by_kind(client, ana, env):
    env(ADMIN_EMAILS=ANA, USER_QUOTA_AGENT=1)
    metrics.reset()
    assert client.post("/v1/agent/ask", headers=ana, json={"question": "Which jobs fit me?"}).status_code == 200
    assert client.post("/v1/agent/ask", headers=ana, json={"question": "And now?"}).status_code == 429
    hits = {h["name"]: h["count"] for h in _get(client, ana).json()["guardrails"]["hits"]}
    assert hits == {"quota_agent": 1}


def test_kill_switch_state_and_ai_paused_hits(client, ana, env):
    env(ADMIN_EMAILS=ANA, LLM_KILL_SWITCH="true")
    metrics.reset()
    assert client.post("/v1/agent/ask", headers=ana, json={"question": "Which jobs fit me?"}).status_code == 503
    body = _get(client, ana).json()
    assert body["ai"]["kill_switch"] is True
    assert {h["name"]: h["count"] for h in body["guardrails"]["hits"]} == {"ai_paused": 1}
    assert body["service"]["error_rate_5xx"] == 1.0
