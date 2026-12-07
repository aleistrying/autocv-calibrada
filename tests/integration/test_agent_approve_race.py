"""Approving one assistant answer from several requests at once runs its action exactly once.

QA review (2026-12-07): six concurrent approves of one run gave five 200s and one 409, because each request
read "executed: false" before any of them wrote. approve() now claims the run with a conditional UPDATE.
"""

import threading
import time

from sqlalchemy import select

from ai import agent as agent_module
from backend.app.db import SessionLocal
from backend.app.errors import AppError
from backend.app.models import AgentRun, Application, Posting, User
from backend.app.services import applications
from tests.unit.test_agent_hardening import ScriptedModel, final, tool, user

N_REQUESTS = 6


def _proposed_run(session) -> tuple[int, int]:
    """(user id, run id) of an answer that proposes marking a job as applied."""
    ana = user(session, "ana")
    pid = session.scalar(select(Posting.id).where(Posting.title == "Data Analyst, Public Health"))
    model = ScriptedModel([
        tool("update_application", {"posting_query": "Data Analyst, Public Health", "status": "applied"}),
        final("I can mark it as applied.", [pid]),
    ])
    answer = agent_module.ask(session, ana, "Mark the Data Analyst, Public Health job as applied.", provider=model)
    assert answer.proposed_action is not None
    return ana.id, answer.run_id


def test_concurrent_approves_run_the_action_once(seeded, monkeypatch):
    user_id, run_id = _proposed_run(seeded)
    calls = []
    real = applications.create_or_update

    def slow_create_or_update(session, user, body):
        calls.append(body.posting_id)
        time.sleep(0.2)  # widen the window between the check and the write
        return real(session, user, body)

    monkeypatch.setattr(applications, "create_or_update", slow_create_or_update)
    barrier = threading.Barrier(N_REQUESTS)
    results: list[object] = []
    lock = threading.Lock()

    def approve_once():
        session = SessionLocal()
        try:
            owner = session.get(User, user_id)
            barrier.wait()
            agent_module.approve(session, owner, run_id)
            outcome: object = 200
        except AppError as e:
            outcome = (e.status, e.code)
        except Exception as e:  # noqa: BLE001 - a crash is a result the assert below shows
            outcome = type(e).__name__
        finally:
            session.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=approve_once) for _ in range(N_REQUESTS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert len(calls) == 1, f"the action ran {len(calls)} times; results: {results}"
    assert sorted(results, key=str) == sorted([200] + [(409, "already_approved")] * (N_REQUESTS - 1), key=str)
    check = SessionLocal()
    try:
        assert check.get(AgentRun, run_id).answer["executed"] is True
        apps = check.scalars(select(Application).where(Application.user_id == user_id)).all()
        assert [a.status for a in apps] == ["applied"]
    finally:
        check.close()


def test_a_failed_write_releases_the_claim(seeded, monkeypatch):
    """If the write fails, nothing is marked executed: pressing Approve again works."""
    user_id, run_id = _proposed_run(seeded)
    real = applications.create_or_update

    def broken(session, user, body):
        raise AppError(404, "not_found", "Job not found.")

    monkeypatch.setattr(applications, "create_or_update", broken)
    try:
        agent_module.approve(seeded, seeded.get(User, user_id), run_id)
    except AppError as e:
        assert e.status == 404
    monkeypatch.setattr(applications, "create_or_update", real)
    action, app = agent_module.approve(seeded, seeded.get(User, user_id), run_id)
    assert app.status == "applied"
    seeded.expire_all()
    assert seeded.get(AgentRun, run_id).answer["executed"] is True
