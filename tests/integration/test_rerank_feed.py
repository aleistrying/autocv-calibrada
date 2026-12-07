"""AI re-rank mode through the API: off by default, server switch, gates and labels untouched, cache, quota."""

import logging

import pytest
from sqlalchemy import func, select

from ai.llm import call_stats
from backend.app import ratelimit
from backend.app.config import get_settings
from backend.app.models import LLMCall, RerankCache, User


@pytest.fixture
def settings_env(monkeypatch):
    def apply(**values):
        for k, v in values.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
    ratelimit.reset()
    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def _prefs(client, headers) -> dict:
    return client.get("/v1/profile", headers=headers).json()["preferences"]


def _set_mode(client, headers, mode: str, **extra) -> dict:
    prefs = {k: v for k, v in _prefs(client, headers).items() if k != "updated_at"}
    r = client.put("/v1/profile", headers=headers, json={"preferences": {**prefs, "rank_mode": mode, **extra}})
    assert r.status_code == 200, r.text
    return r.json()["preferences"]


def _feed(client, headers, **params) -> dict:
    r = client.get("/v1/jobs/feed", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_rules_is_the_default_and_adds_nothing(client, ana):
    assert _prefs(client, ana)["rank_mode"] == "rules"
    body = _feed(client, ana)
    assert body["rank_mode"] == "rules" and body["rank_note"] is None
    assert all(it.get("ai_rerank") is None for it in body["items"])
    assert client.get("/v1/auth/config").json()["rerank_enabled"] is False


def test_server_switch_off_keeps_rules_order_without_calling_the_model(client, ana, seeded):
    rules = _feed(client, ana)
    _set_mode(client, ana, "ai")
    before = call_stats()["provider_calls"]
    body = _feed(client, ana)
    assert call_stats()["provider_calls"] == before
    assert body["rank_mode"] == "rules" and "off" in body["rank_note"]
    assert [it["posting"]["id"] for it in body["items"]] == [it["posting"]["id"] for it in rules["items"]]


def test_saving_preferences_without_rank_mode_keeps_it(client, ana):
    _set_mode(client, ana, "ai")
    prefs = {k: v for k, v in _prefs(client, ana).items() if k not in ("updated_at", "rank_mode")}
    client.put("/v1/profile", headers=ana, json={"preferences": prefs})
    assert _prefs(client, ana)["rank_mode"] == "ai"


def test_ai_mode_reorders_only_what_the_rules_show_and_keeps_labels(client, ana, seeded, settings_env):
    settings_env(LLM_RERANK_ENABLED="true")
    _set_mode(client, ana, "ai", feed_cap=50)
    ai = _feed(client, ana)
    _set_mode(client, ana, "rules", feed_cap=50)
    rules = _feed(client, ana, include_blocked="false")
    blocked = _feed(client, ana, include_blocked="true")
    fail_ids = {it["posting"]["id"] for it in blocked["items"] if it["match"]["eligibility"] == "FAIL"}

    assert ai["rank_mode"] == "ai"
    ai_ids, rules_ids = [it["posting"]["id"] for it in ai["items"]], [it["posting"]["id"] for it in rules["items"]]
    assert sorted(ai_ids) == sorted(rules_ids)  # same jobs: the judge never un-hides or hides one
    assert not set(ai_ids) & fail_ids
    labels = {it["posting"]["id"]: it["match"]["fit_label"] for it in rules["items"]}
    assert all(it["match"]["fit_label"] == labels[it["posting"]["id"]] for it in ai["items"])
    judged = [it for it in ai["items"] if it["ai_rerank"]]
    assert judged, "the fake judge should score the jobs"
    scores = [it["ai_rerank"]["score"] for it in judged]
    assert scores == sorted(scores, reverse=True)
    assert all(it["ai_rerank"]["reason"] and it["ai_rerank"]["quote"] for it in judged)
    assert all(it.get("ai_rerank") is None for it in rules["items"])


def test_a_reload_costs_nothing_and_a_profile_change_judges_again(client, ana, seeded, settings_env):
    settings_env(LLM_RERANK_ENABLED="true")
    _set_mode(client, ana, "ai")
    _feed(client, ana)
    uid = seeded.scalar(select(User.id).where(User.email.like("ana%")))
    rows = seeded.scalar(select(func.count()).select_from(RerankCache).where(RerankCache.user_id == uid))
    assert rows > 0
    before = call_stats()["provider_calls"]
    _feed(client, ana)
    assert call_stats()["provider_calls"] == before  # every judgment came from the cache

    # A skill Ana lacks: re-adding one she has (tableau) now updates that fact and changes nothing.
    client.put("/v1/profile", headers=ana, json={"new_facts": [{"kind": "skill", "value": "snowflake"}]})
    _feed(client, ana)
    assert call_stats()["provider_calls"] > before


def test_quota_used_up_falls_back_to_rules_order(client, ana, seeded, settings_env):
    settings_env(LLM_RERANK_ENABLED="true", LLM_RATE_LIMIT_PER_HOUR=1)
    rules = _feed(client, ana)
    _set_mode(client, ana, "ai")
    user = seeded.scalar(select(User).where(User.email.like("ana%")))
    ratelimit.check_llm_quota(user)  # the hour's one AI request is gone
    body = _feed(client, ana)
    assert body["rank_mode"] == "rules" and "limit" in body["rank_note"]
    assert [it["posting"]["id"] for it in body["items"]] == [it["posting"]["id"] for it in rules["items"]]


def test_a_feed_with_new_judgments_counts_one_ai_request(client, ana, seeded, settings_env):
    settings_env(LLM_RERANK_ENABLED="true", LLM_RATE_LIMIT_PER_HOUR=1)
    _set_mode(client, ana, "ai")
    assert _feed(client, ana)["rank_mode"] == "ai"
    assert _feed(client, ana)["rank_mode"] == "ai"  # cached: no new request needed
    r = client.post("/v1/analyze", headers=ana, json={"text": "Junior Data Analyst - Toronto\n\n" + "SQL " * 30})
    assert r.status_code == 429


def test_rerank_logs_metadata_only(client, ana, seeded, settings_env, caplog):
    settings_env(LLM_RERANK_ENABLED="true")
    _set_mode(client, ana, "ai")
    client.put("/v1/profile", headers=ana, json={"new_facts": [{"kind": "skill", "value": "zzsecretskill"}]})
    with caplog.at_level(logging.DEBUG):
        _feed(client, ana)
    assert "zzsecretskill" not in caplog.text
    calls = seeded.scalars(select(LLMCall).where(LLMCall.purpose == "rerank")).all()
    assert calls and all(c.prompt_name == "rerank_judge" and c.prompt_version == "1" for c in calls)
    assert all("zzsecretskill" not in (c.error or "") for c in calls)


def test_sorting_by_date_or_salary_is_never_reranked(client, ana, settings_env):
    settings_env(LLM_RERANK_ENABLED="true")
    _set_mode(client, ana, "ai")
    body = _feed(client, ana, sort="date")
    assert body["rank_mode"] == "rules" and all(it.get("ai_rerank") is None for it in body["items"])


def test_wide_scope_shows_only_weak_jobs_the_judge_scores_high_and_never_a_fail(client, ana, seeded, settings_env):
    """RERANK_SCOPE=wide (experimental): on-target weak jobs are judged too; one joins the list only with a score of
    RERANK_WIDE_MIN_SCORE or more, keeps its weak label, and FAIL jobs stay hidden."""
    settings_env(LLM_RERANK_ENABLED="true", RERANK_SCOPE="wide", RERANK_WIDE_MIN_DIRECTION="0",
                 RERANK_WIDE_MIN_SCORE="0")
    _set_mode(client, ana, "rules", feed_cap=50)
    rules = _feed(client, ana)
    fail_ids = {it["posting"]["id"] for it in _feed(client, ana, include_blocked="true")["items"]
                if it["match"]["eligibility"] == "FAIL"}
    _set_mode(client, ana, "ai", feed_cap=50)
    wide = _feed(client, ana)
    rules_ids = {it["posting"]["id"] for it in rules["items"]}
    extra = [it for it in wide["items"] if it["posting"]["id"] not in rules_ids]
    assert wide["rank_mode"] == "ai" and rules_ids <= {it["posting"]["id"] for it in wide["items"]}
    assert extra and all(it["match"]["fit_label"] == "weak" and it["ai_rerank"] for it in extra)
    assert not {it["posting"]["id"] for it in wide["items"]} & fail_ids
    assert wide["hidden_weak"] == rules["hidden_weak"] - len(extra)

    settings_env(RERANK_WIDE_MIN_SCORE="101")  # no score reaches it: the list is the visible one again
    strict = _feed(client, ana)
    assert {it["posting"]["id"] for it in strict["items"]} == rules_ids


def test_visible_scope_is_the_default_and_ignores_weak_jobs(client, ana, seeded, settings_env):
    settings_env(LLM_RERANK_ENABLED="true")
    assert get_settings().RERANK_SCOPE == "visible"
    _set_mode(client, ana, "ai", feed_cap=50)
    assert all(it["match"]["fit_label"] != "weak" for it in _feed(client, ana)["items"])


def test_wide_scope_never_judges_a_fail_job_even_with_include_blocked(client, ana, seeded, settings_env):
    """QA review: with include_blocked=true, FAIL-gated weak jobs were passed to the judge as wide extras and could
    join the list as if they were on-target weak jobs. FAIL rows are never extras."""
    settings_env(LLM_RERANK_ENABLED="true", RERANK_SCOPE="wide", RERANK_WIDE_MIN_DIRECTION="0",
                 RERANK_WIDE_MIN_SCORE="0")
    _set_mode(client, ana, "rules", feed_cap=50)
    blocked_rules = _feed(client, ana, include_blocked="true")
    rules_ids = {it["posting"]["id"] for it in blocked_rules["items"]}
    _set_mode(client, ana, "ai", feed_cap=50)
    wide = _feed(client, ana, include_blocked="true")
    extra = [it for it in wide["items"] if it["posting"]["id"] not in rules_ids]
    assert extra, "the wide scope should still bring in on-target weak jobs"
    assert all(it["match"]["fit_label"] == "weak" for it in extra)
    assert not [it["posting"]["id"] for it in extra if it["match"]["eligibility"] == "FAIL"]
