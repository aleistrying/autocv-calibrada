"""P4: a question ABOUT a status ("Did I mark ... as applied?") asks for a fact, so no change is proposed."""

import pytest
from sqlalchemy import select

from ai.agent import ask, write_requested
from backend.app.models import Posting
from tests.unit.test_agent_hardening import ScriptedModel, app_count, final, last_run, tool, user


def _cad(session) -> Posting:
    return session.scalars(select(Posting).where(Posting.title == "CAD Technician")).first()


@pytest.mark.parametrize("question", [
    "Did I mark the CAD Technician job as applied?",
    "Have I applied to the CAD Technician job?",
    "Is the CAD Technician job marked as applied?",
])
def test_a_state_question_is_not_a_write_request(seeded, question):
    action = {"args": {"posting_id": _cad(seeded).id, "status": "applied"}}
    assert not write_requested(seeded, question, action)


@pytest.mark.parametrize("question", [
    "Mark the CAD Technician job as applied",
    "Can you mark the CAD Technician job as applied?",
    "Please set the CAD Technician job to applied.",
])
def test_a_real_request_still_passes(seeded, question):
    action = {"args": {"posting_id": _cad(seeded).id, "status": "applied"}}
    assert write_requested(seeded, question, action)


def test_a_dropped_proposal_tells_the_model_the_current_status_not_the_proposal(seeded):
    """The model calls update_application on a status question; it sees 'not proposed', never the proposal."""
    ben = user(seeded, "ben")
    pid = _cad(seeded).id
    model = ScriptedModel([
        tool("update_application", {"posting_id": pid, "status": "applied"}),
        final("The CAD Technician job is not in your applications yet.", [pid]),
    ])
    before = app_count(seeded)
    answer = ask(seeded, ben, "Did I mark the CAD Technician job as applied?", provider=model)
    assert answer.proposed_action is None and app_count(seeded) == before
    assert any("blocked" in s for s in last_run(seeded).steps)
    seen = model.requests[-1].user
    assert '"not_proposed"' in seen and "is not in your applications" in seen
    assert '"summary"' not in seen  # the dropped proposal is not shown to the model


def test_fake_answers_a_state_question_with_the_current_status(seeded):
    answer = ask(seeded, user(seeded, "ben"), "Did I mark the CAD Technician job as applied?")
    assert answer.proposed_action is None
    assert "is not in your applications" in answer.answer and "approve" not in answer.answer.lower()
