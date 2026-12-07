"""The match cache is keyed by the profile hash, and feedback only reaches what the caller can see."""

from sqlalchemy import select

from backend.app.models import Feedback, Match, User
from backend.app.services.jobs import profile_hash, profile_view, rescore_user
from tests.conftest import pid

PRIVATE_TEXT = ("Junior Glassblower - Ottawa, ON (Hybrid)\n\nRequirements:\n- Glassblowing\n- SQL\n\n"
                "Salary: $45,000 - $55,000 per year.")


def _ana(session) -> User:
    return session.scalar(select(User).where(User.email == "ana.demo@example.com"))


def _hashes(session, user: User) -> set[str]:
    return set(session.scalars(select(Match.profile_hash).where(Match.user_id == user.id)))


def test_unchanged_profile_is_not_rescored(client, ana, seeded):
    client.get("/v1/jobs/feed", headers=ana)  # fills the cache
    user = _ana(seeded)
    assert rescore_user(seeded, user) == 0


def test_editing_a_fact_changes_the_hash_and_rescoring_uses_it(client, ana, seeded):
    client.get("/v1/jobs/feed", headers=ana)
    user = _ana(seeded)
    before = profile_hash(profile_view(seeded, user))
    assert _hashes(seeded, user) == {before}

    sql = next(f for f in client.get("/v1/profile", headers=ana).json()["facts"] if f["value"] == "sql")
    assert client.patch(f"/v1/profile/facts/{sql['id']}", headers=ana, json={"level": 1}).status_code == 200
    seeded.expire_all()
    after = profile_hash(profile_view(seeded, user))
    assert after != before

    client.get("/v1/jobs/feed", headers=ana)  # the next feed load rescores
    seeded.expire_all()
    assert _hashes(seeded, user) == {after}


def test_changing_a_preference_changes_the_hash(client, ana, seeded):
    user = _ana(seeded)
    before = profile_hash(profile_view(seeded, user))
    r = client.put("/v1/profile", headers=ana, json={"preferences": {"feed_cap": 5, "posted_within_days": 7}})
    assert r.status_code == 200
    seeded.expire_all()
    assert profile_hash(profile_view(seeded, user)) != before


def test_feedback_on_a_visible_job_is_stored_for_the_caller(client, ana, seeded):
    r = client.post("/v1/feedback", headers=ana,
                    json={"target_type": "match", "target_id": pid(seeded, "fx-005"), "value": 1})
    assert r.status_code == 201
    row = seeded.get(Feedback, r.json()["id"])
    assert row.user_id == _ana(seeded).id and row.value == 1


def test_feedback_on_another_users_private_job_or_answer_is_404(client, ana, ben, seeded):
    private = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT}).json()["posting"]["id"]
    r = client.post("/v1/feedback", headers=ben, json={"target_type": "match", "target_id": private, "value": -1})
    assert r.status_code == 404

    answer = client.post("/v1/agent/ask", headers=ana, json={"question": "Which jobs fit me best?"})
    assert answer.status_code == 200
    run_id = answer.json().get("run_id")
    assert run_id is not None
    r = client.post("/v1/feedback", headers=ben, json={"target_type": "agent_answer", "target_id": run_id,
                                                         "value": -1})
    assert r.status_code == 404


def test_feedback_value_must_be_plus_or_minus_one(client, ana, seeded):
    r = client.post("/v1/feedback", headers=ana,
                    json={"target_type": "match", "target_id": pid(seeded, "fx-005"), "value": 5})
    assert r.status_code == 422


def test_a_fact_that_expires_leaves_the_profile_and_changes_the_hash(client, ana, seeded):
    """Setting valid_until to a past day removes the fact from matching, so the cache must be recomputed."""
    from datetime import date, timedelta

    client.get("/v1/jobs/feed", headers=ana)
    user = _ana(seeded)
    before = profile_hash(profile_view(seeded, user))
    sql = next(f for f in client.get("/v1/profile", headers=ana).json()["facts"] if f["value"] == "sql")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.patch(f"/v1/profile/facts/{sql['id']}", headers=ana, json={"valid_until": yesterday})
    assert r.status_code == 200, r.text

    seeded.expire_all()
    view = profile_view(seeded, user)
    assert "sql" not in {f.value for f in view.facts}
    assert profile_hash(view) != before
    client.get("/v1/jobs/feed", headers=ana)
    seeded.expire_all()
    assert _hashes(seeded, user) == {profile_hash(profile_view(seeded, user))}


def test_valid_until_before_start_date_is_refused(client, ana):
    sql = next(f for f in client.get("/v1/profile", headers=ana).json()["facts"] if f["value"] == "sql")
    r = client.patch(f"/v1/profile/facts/{sql['id']}", headers=ana,
                     json={"start_date": "2024-06-01", "valid_until": "2024-01-01"})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "invalid_dates"
