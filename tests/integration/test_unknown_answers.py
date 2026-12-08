"""Answering a job's "Needs your answer" (PUT /v1/profile new_facts): the answer is saved once, the jobs are
rescored in the same request, and a driver's licence answered once answers every wording of it."""

from sqlalchemy import select

from backend.app.models import Fact, Match, User
from backend.app.services.jobs import profile_hash, profile_view

DRIVING_JOB = ("Delivery Driver - Ottawa, ON\n\nRequirements:\n- Valid G2 driver's licence with a clean abstract\n"
               "- Customer service")
OTHER_WORDING = ("Field Coordinator - Ottawa, ON\n\nRequirements:\n- Minimum Class 5 driver's license\n"
                 "- Scheduling")


def _ana(session) -> User:
    return session.scalar(select(User).where(User.email == "ana.demo@example.com"))


def _licence_gate(client, headers, posting_id):
    gates = client.get(f"/v1/jobs/{posting_id}", headers=headers).json()["match"]["gates"]
    return next(g for g in gates if g["name"] == "licence")


def test_licence_question_is_short_and_one_answer_covers_other_wordings(client, ana, seeded):
    first = client.post("/v1/analyze", headers=ana, json={"text": DRIVING_JOB}).json()
    gate = next(g for g in first["match"]["gates"] if g["name"] == "licence")
    assert gate["status"] == "UNKNOWN"
    assert gate["reason"] == "Needs your answer: do you hold G2 driver's licence?"

    answer = {"new_facts": [{"kind": "licence", "value": "G2 driver's licence"}]}
    r = client.put("/v1/profile", headers=ana, json=answer)
    assert r.status_code == 200
    assert _licence_gate(client, ana, first["posting"]["id"])["status"] == "PASS"

    other = client.post("/v1/analyze", headers=ana, json={"text": OTHER_WORDING}).json()
    assert next(g for g in other["match"]["gates"] if g["name"] == "licence")["status"] == "PASS"


def test_an_answer_rescores_in_the_same_request(client, ana, seeded):
    client.get("/v1/jobs/feed", headers=ana)  # fills the cache
    answer = {"new_facts": [{"kind": "language", "value": "French", "level": 3}]}
    r = client.put("/v1/profile", headers=ana, json=answer)
    assert r.status_code == 200
    user = _ana(seeded)
    seeded.expire_all()
    current = profile_hash(profile_view(seeded, user))
    # Every cached match already uses the new profile, so the drawer and the Radar read them without rescoring.
    assert set(seeded.scalars(select(Match.profile_hash).where(Match.user_id == user.id))) == {current}


def test_the_same_answer_twice_updates_one_fact(client, ana, seeded):
    for level in (1, 3):
        r = client.put("/v1/profile", headers=ana,
                       json={"new_facts": [{"kind": "language", "value": "Portuguese", "level": level}]})
        assert r.status_code == 200
    rows = seeded.scalars(select(Fact).where(Fact.user_id == _ana(seeded).id, Fact.kind == "language",
                                             Fact.value.ilike("portuguese"))).all()
    assert len(rows) == 1 and rows[0].level == 3 and rows[0].confirmed


def test_an_answer_with_dates_that_contradict_the_saved_ones_is_refused(client, ana, seeded):
    body = {"new_facts": [{"kind": "licence", "value": "PMP", "start_date": "2024-01-01"}]}
    assert client.put("/v1/profile", headers=ana, json=body).status_code == 200
    body = {"new_facts": [{"kind": "licence", "value": "PMP", "valid_until": "2020-01-01"}]}
    r = client.put("/v1/profile", headers=ana, json=body)
    assert r.status_code == 422 and r.json()["code"] == "invalid_dates"


def _pmp_facts(user_id: int) -> list[Fact]:
    from backend.app.db import SessionLocal

    check = SessionLocal()
    try:
        return check.scalars(select(Fact).where(Fact.user_id == user_id, Fact.kind == "licence",
                                                Fact.value == "PMP")).all()
    finally:
        check.close()


def test_a_double_click_on_yes_saves_the_fact_once(seeded, monkeypatch):
    """QA review 2026-12-07: a double click on "Yes, I hold it" sent two PUTs at once and saved "PMP, PMP". Both
    requests read "no PMP yet" before either wrote; the duplicate is now removed in the request that adds it."""
    import threading
    import time

    from backend.app.db import SessionLocal
    from backend.app.schemas import ProfilePut
    from backend.app.services import profile as profile_service

    user_id = _ana(seeded).id
    real = profile_service.create_facts

    def slow_create_facts(*args, **kwargs):
        time.sleep(0.2)  # both requests have read "no PMP yet" before either writes
        return real(*args, **kwargs)

    monkeypatch.setattr(profile_service, "create_facts", slow_create_facts)
    barrier = threading.Barrier(2)
    errors: list[str] = []

    def answer_yes():
        session = SessionLocal()
        try:
            owner = session.get(User, user_id)
            barrier.wait()
            profile_service.update_profile(session, owner, ProfilePut(new_facts=[{"kind": "licence", "value": "PMP"}]))
        except Exception as e:  # noqa: BLE001 - shown by the assert below
            errors.append(type(e).__name__)
        finally:
            session.close()

    threads = [threading.Thread(target=answer_yes) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    assert len(_pmp_facts(user_id)) == 1


def test_drop_duplicate_facts_keeps_the_oldest(seeded):
    from backend.app.schemas import FactCreate
    from backend.app.services.profile import create_facts, drop_duplicate_facts

    ana = _ana(seeded)
    first = create_facts(seeded, ana, [FactCreate(kind="licence", value="PMP")])[0]
    create_facts(seeded, ana, [FactCreate(kind="licence", value="pmp ")])  # what a racing request inserts
    assert drop_duplicate_facts(seeded, ana, {("licence", "pmp")}) == 1
    seeded.commit()
    assert [f.id for f in _pmp_facts(ana.id)] == [first.id]
    assert drop_duplicate_facts(seeded, ana, {("licence", "pmp")}) == 0  # a repeat is a no-op
