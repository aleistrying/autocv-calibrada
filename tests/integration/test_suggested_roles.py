"""Suggested roles API (list, accept, dismiss, AI refresh), user isolation and the feed's matched_via tag."""

from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import Preferences, SuggestedTitle, User


def _roles(client, headers):
    r = client.get("/v1/preferences/roles", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_list_suggests_adjacent_roles_from_the_taxonomy(client, ana):
    out = _roles(client, ana)
    titles = [i["title"] for i in out["items"]]
    assert 3 <= len(titles) <= 6 and "BI Developer" in titles
    assert {"Data Analyst", "Business Intelligence Analyst"}.isdisjoint(titles)  # Ana's own targets
    assert all(i["source"] == "taxonomy" and i["status"] == "suggested" and i["why"] for i in out["items"])
    assert out["llm_available"] is False
    assert [i["title"] for i in _roles(client, ana)["items"]] == titles  # stable on reload


def test_dismissed_is_never_suggested_again_and_accepted_stays_listed(client, ana):
    items = _roles(client, ana)["items"]
    first, second = items[0], items[1]
    r = client.post(f"/v1/preferences/roles/{first['id']}/dismiss", headers=ana)
    assert r.status_code == 200 and r.json()["status"] == "dismissed"
    r = client.post(f"/v1/preferences/roles/{second['id']}/accept", headers=ana)
    assert r.status_code == 200 and r.json()["status"] == "accepted"

    after = _roles(client, ana)["items"]
    titles = [i["title"] for i in after]
    assert first["title"] not in titles  # the list was topped up, but never with the dismissed title
    assert {"title": second["title"], "status": "accepted"}.items() <= next(
        i for i in after if i["id"] == second["id"]).items()
    assert len([i for i in after if i["status"] == "suggested"]) <= 6
    assert client.post(f"/v1/preferences/roles/{first['id']}/maybe", headers=ana).status_code == 422


def test_a_user_can_only_see_and_act_on_their_own_suggestions(client, ana, ben):
    ana_item = _roles(client, ana)["items"][0]
    ben_ids = {i["id"] for i in _roles(client, ben)["items"]}
    assert ana_item["id"] not in ben_ids
    for action in ("accept", "dismiss"):
        r = client.post(f"/v1/preferences/roles/{ana_item['id']}/{action}", headers=ben)
        assert r.status_code == 404
    assert next(i for i in _roles(client, ana)["items"] if i["id"] == ana_item["id"])["status"] == "suggested"
    assert client.get("/v1/preferences/roles").status_code == 401


def test_ai_refresh_is_off_by_default_and_validated_when_on(client, ana, monkeypatch):
    assert client.post("/v1/preferences/roles/refresh", headers=ana).status_code == 409
    monkeypatch.setenv("ROLE_SUGGEST_LLM", "true")
    get_settings.cache_clear()
    try:
        before = [i["title"] for i in _roles(client, ana)["items"]]
        r = client.post("/v1/preferences/roles/refresh", headers=ana)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["llm_available"] is True
        # The fake model returns the taxonomy's candidates: same open titles, none of Ana's own.
        assert [i["title"] for i in out["items"]][:len(before)] == before
        assert {"Data Analyst", "Business Intelligence Analyst"}.isdisjoint(i["title"] for i in out["items"])
    finally:
        monkeypatch.delenv("ROLE_SUGGEST_LLM")
        get_settings.cache_clear()


def test_feed_tags_jobs_found_through_an_accepted_suggestion(client, ana, seeded):
    """Ana keeps only "Business Intelligence Analyst" and accepts "Data Analyst" as a suggested role: the Data
    Analyst jobs in her feed say so, the BI job does not."""
    user = seeded.scalar(select(User).where(User.email == "ana.demo@example.com"))
    seeded.get(Preferences, user.id).target_titles = ["Business Intelligence Analyst"]
    seeded.add(SuggestedTitle(user_id=user.id, title="Data Analyst", title_key="data analyst", source="taxonomy",
                              status="accepted", why="test"))
    seeded.commit()
    feed = client.get("/v1/jobs/feed", headers=ana).json()["items"]
    via = {i["posting"]["title"]: i["matched_via"] for i in feed}
    assert via["Data Analyst"] == {"kind": "suggested_role", "title": "Data Analyst"}
    assert via.get("Business Intelligence Analyst", None) is None
