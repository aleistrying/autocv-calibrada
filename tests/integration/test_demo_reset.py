"""POST /demo/reset: off by default (404); on, it removes what the demo added to Ana and Ben and nothing else."""

from sqlalchemy import func, select

from backend.app import auth  # noqa: F401  (imports the app modules first; see test_cv_upload_limits.py)
from backend.app.config import get_settings
from backend.app.models import Application, Fact, Posting, User


def test_reset_is_off_by_default(client):
    assert client.post("/demo/reset").status_code == 404


def test_reset_removes_what_the_demo_added(client, seeded, monkeypatch):
    monkeypatch.setenv("DEMO_RESET", "true")
    monkeypatch.setenv("DEMO_LOGIN", "true")
    get_settings.cache_clear()
    ana = seeded.scalar(select(User).where(User.email == "ana.demo@example.com"))
    seeded_facts = seeded.scalar(select(func.count()).select_from(Fact).where(Fact.user_id == ana.id))
    seeded.add(Fact(user_id=ana.id, kind="licence", value="PMP", source="user", confirmed=True))
    pid = seeded.scalar(select(Posting.id).limit(1))
    seeded.add(Application(user_id=ana.id, posting_id=pid, status="saved"))
    seeded.commit()
    r = client.post("/demo/reset")
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    seeded.expire_all()
    assert seeded.scalar(select(func.count()).select_from(Fact).where(Fact.user_id == ana.id)) == seeded_facts
    assert seeded.scalar(select(func.count()).select_from(Application).where(Application.user_id == ana.id)) == 0
    get_settings.cache_clear()
