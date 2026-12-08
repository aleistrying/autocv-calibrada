"""Applications through the API: the event log records every real change, invalid moves change nothing, and deadlines
are kept (the frontend builds the upcoming list from them)."""

from sqlalchemy import select

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.models import ApplicationEvent
from tests.conftest import pid


def _track(client, headers, posting_id: int, status: str = "saved", deadline: str | None = None) -> dict:
    body = {"posting_id": posting_id, "status": status}
    if deadline:
        body["deadline"] = deadline
    r = client.post("/v1/applications", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_event_log_records_each_real_change_in_order(client, ana, seeded):
    app = _track(client, ana, pid(seeded, "fx-005"))
    for status in ("applied", "interview", "offer"):
        r = client.patch(f"/v1/applications/{app['id']}", headers=ana, json={"status": status})
        assert r.status_code == 200, r.text

    events = client.get(f"/v1/applications/{app['id']}", headers=ana).json()["events"]
    assert [(e["from_status"], e["to_status"]) for e in events] == [
        (None, "saved"), ("saved", "applied"), ("applied", "interview"), ("interview", "offer")]
    # The four events are written back to back, so their timestamps can tie, and a sort on `at` then passes
    # whatever the order. The event id is the write order: the API must list the events in exactly that order.
    seeded.expire_all()
    written = seeded.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app["id"])
                             .order_by(ApplicationEvent.id)).all()
    assert [(e.from_status, e.to_status) for e in written] == [(e["from_status"], e["to_status"]) for e in events]


def test_invalid_move_is_refused_and_writes_no_event(client, ana, seeded):
    app = _track(client, ana, pid(seeded, "fx-006"))
    before = client.get(f"/v1/applications/{app['id']}", headers=ana).json()

    r = client.patch(f"/v1/applications/{app['id']}", headers=ana, json={"status": "offer"})  # saved -> offer
    assert r.status_code == 409 and r.json()["code"] == "invalid_transition"

    after = client.get(f"/v1/applications/{app['id']}", headers=ana).json()
    assert after["status"] == "saved"
    assert after["events"] == before["events"]


def test_deadline_is_kept_and_shown_in_the_list(client, ana, seeded):
    app = _track(client, ana, pid(seeded, "fx-007"))
    r = client.patch(f"/v1/applications/{app['id']}", headers=ana, json={"deadline": "2027-03-01T17:00:00Z"})
    assert r.status_code == 200, r.text
    assert r.json()["deadline"].startswith("2027-03-01T17:00:00")

    listed = {a["id"]: a for a in client.get("/v1/applications", headers=ana).json()}
    assert listed[app["id"]]["deadline"].startswith("2027-03-01T17:00:00")
