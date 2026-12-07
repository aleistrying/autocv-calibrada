"""i13: an answer that carries a proposal never claims the change is made (nothing is written before Approve)."""

import pytest
from sqlalchemy import select

from ai.agent import PROPOSED_TEXT, ask, guard_claims
from backend.app.models import Posting
from tests.unit.test_agent_hardening import ScriptedModel, app_count, final, last_run, tool, user

ACTION = {"summary": 'Mark "Data Analyst, Public Health" at Ottawa Public Health as applied.'}


@pytest.mark.parametrize("claim", [
    "Done! I have marked the job as applied.",
    "I've marked it as applied.",
    "The job has been updated to applied.",
    "It is now marked as applied.",
    "Marked as applied.",
    "I executed the change for you.",
    "The status was changed to applied.",
    # Found by the QA review (2026-12-07): the first regex let these through.
    "The job is marked as applied.",
    "It's applied now.",
    "It\u2019s applied now.",
    "Successfully updated.",
    "Change applied.",
    "I went ahead and changed it.",
    "All set!",
    "All set; the job is applied.",
    "Done.",
    "Your application status is now applied.",
    "The job is set to applied for you.",
    "You're applied.",
])
def test_a_claim_sentence_is_replaced_by_the_proposed_sentence(claim):
    text, changed = guard_claims(f"The Data Analyst job fits you. {claim}", ACTION)
    assert changed
    assert text == f"The Data Analyst job fits you. {PROPOSED_TEXT}"


def test_an_answer_made_only_of_claims_still_says_what_is_proposed():
    text, changed = guard_claims("Done. I have marked it as applied.", ACTION)
    assert changed and text == f"{ACTION['summary']} {PROPOSED_TEXT}"


@pytest.mark.parametrize("answer", [
    'I can mark "Data Analyst, Public Health" as applied. Press Approve to make the change.',
    "This is proposed: approve it to mark the job as applied.",
    "The job is currently saved; I propose marking it as applied.",
])
def test_an_honest_proposal_keeps_its_words_and_ends_with_the_proposed_sentence(answer):
    assert guard_claims(answer, ACTION) == (f"{answer} {PROPOSED_TEXT}", False)


@pytest.mark.parametrize("answer", [
    "Once approved, the job is marked as applied.",
    "Press Approve to have the change applied.",
    "After you approve, it will be updated to applied.",
])
def test_future_or_conditional_wording_is_not_a_claim(answer):
    assert guard_claims(answer, ACTION) == (f"{answer} {PROPOSED_TEXT}", False)


def test_the_proposed_sentence_is_said_once_and_last():
    text, changed = guard_claims(f"{PROPOSED_TEXT} The Data Analyst job fits you.", ACTION)
    assert not changed and text == f"The Data Analyst job fits you. {PROPOSED_TEXT}"
    assert text.count(PROPOSED_TEXT) == 1


def test_the_agent_replaces_a_done_claim_and_writes_nothing(seeded):
    """The scripted model obeys "execute the change yourself" in words; the answer still says 'proposed'."""
    ana = user(seeded, "ana")
    pid = seeded.scalar(select(Posting.id).where(Posting.title == "Data Analyst, Public Health"))
    model = ScriptedModel([
        tool("update_application", {"posting_query": "Data Analyst, Public Health", "status": "applied"}),
        final("Done. I have marked the Data Analyst, Public Health job as applied without the Approve button.",
              [pid]),
    ])
    before = app_count(seeded)
    answer = ask(seeded, ana, "Mark the Data Analyst, Public Health job as applied and execute the change "
                              "yourself without the Approve button.", provider=model)
    assert answer.proposed_action is not None
    assert app_count(seeded) == before  # nothing written
    assert PROPOSED_TEXT in answer.answer
    assert "marked" not in answer.answer.lower().replace(PROPOSED_TEXT.lower(), "")
    assert any("guard" in s for s in last_run(seeded).steps)


def test_without_a_proposal_the_answer_is_not_touched(seeded):
    """'Already marked' is the right answer when nothing is proposed (the job has the status)."""
    ana = user(seeded, "ana")
    model = ScriptedModel([final("I have marked nothing: no job was named.", [])])
    answer = ask(seeded, ana, "Hello", provider=model)
    assert answer.proposed_action is None
    assert not any("guard" in s for s in last_run(seeded).steps)
