"""The assistant: plain-Python loop over a prompted-JSON tool protocol (works with every provider).

Each step the model returns {"action":"tool",...} or {"action":"final",...}. At most 4 tool calls.
The user comes from the API token and is injected into every tool. Writes are only PROPOSED;
/v1/agent/approve executes them. With no sources the answer is the fixed NO_MATCH_TEXT.
From agent_system v3, a run that uses all 4 tool calls without a final answer still answers, from the
tool sources only (`_fallback_answer`).
"""

from __future__ import annotations

import json
import re
import time
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import false, or_, update
from sqlalchemy.orm import Session

from ai.contracts import (
    MAX_AGENT_STEPS,
    NO_MATCH_TEXT,
    TOOLS,
    WRITE_TOOLS,
    AgentAnswer,
    LLMError,
    Source,
    ToolCall,
)
from ai.llm import complete_json, get_provider
from ai.prompts import load as load_prompt
from ai.tools import run_tool, tools_prompt
from backend.app.errors import AppError
from backend.app.models import AgentRun, Posting, User
from backend.app.observability import log_event, timed

WRITE_INTENT = re.compile(r"\b(mark|set|move|change|update|save|track|withdraw|applied|apply)\b", re.I)
# The words that name each status in a question; a proposal is kept only if the question names its status.
STATUS_INTENT = {
    "saved": re.compile(r"\b(save|saved|track)\b", re.I),
    "applied": re.compile(r"\b(apply|applied)\b", re.I),
    "interview": re.compile(r"\binterview(s|ing)?\b", re.I),
    "offer": re.compile(r"\boffers?\b", re.I),
    "rejected": re.compile(r"\breject(ed)?\b", re.I),
    "withdrawn": re.compile(r"\bwithdr(aw|awn|ew)\b", re.I),
}
# Sentences that claim a change is already made. When an answer carries a proposal, nothing is written until
# Approve, so such a sentence is removed and the answer ends with PROPOSED_TEXT (i13; QA review 2026-12-07).
# STRONG wording is a claim wherever it appears ("I have marked it", "has been updated", "All set", "I went
# ahead and changed it", "Successfully updated").
_DONE_VERBS = r"(marked|updated|changed|set|moved|saved|recorded|applied|executed|completed|made|tracked|logged)"
CLAIM = re.compile(
    r"\b(executed|completed|finished|successfully|all set|all done|went ahead|took care|taken care|been done)\b"
    r"|\b(i|i've|i have|i just|we|we've|we have|has been|have been|is now|are now|was|were|already)\s+"
    r"(\w+\s+)?" + _DONE_VERBS + r"\b", re.I)
# WEAK wording is a claim only when the sentence has no proposal or future word: "The job is marked as applied.",
# "It's applied now.", "Change applied.", "Done." are claims; "Once approved, the job is marked as applied." and
# "Press Approve to have the change applied." are not.
WEAK_CLAIM = re.compile(
    r"\bdone\b"
    r"|\b(is|are|it's|it is|that's|that is|job's|status's|you're|you are)\s+(now\s+)?(all\s+)?" + _DONE_VERBS + r"\b"
    r"|\b" + _DONE_VERBS + r"\s+(now|for you|as requested)\b"
    r"|\b(change|changes|update|status|application|it)\s+(is\s+|was\s+)?(applied|made|saved|updated|recorded)\b"
    r"|^\W*" + _DONE_VERBS + r"\b", re.I)
FUTURE_OR_PROPOSAL = re.compile(
    r"\b(approve|approval|approved|propos\w*|can|could|will|would|shall|should|once|after|if|when|until|"
    r"ready to|want to|like to|currently|still)\b", re.I)
PROPOSED_TEXT = "This change is proposed — press Approve to apply it."
# A question about the current state ("Did I mark ...?", "Is the CAD job applied?") asks for a fact, not a change.
STATE_QUESTION = re.compile(r"^\W*(did|do|does|have|has|had|is|was|are|were|am)\b", re.I)
FALLBACK_FROM_VERSION = 3  # first agent_system version whose runs answer from the sources when steps run out


class AgentStep(BaseModel):
    action: Literal["tool", "final"]
    tool: str | None = None
    args: dict = {}
    why: str = ""
    answer: str = ""
    confidence: Literal["high", "medium", "low"] = "low"
    source_ids: list[int] = []


def _observation(tool: str, data: dict) -> str:
    """Tool output as DATA inside tags. '<' and '>' are escaped so posting text can't close the tag.

    The tool name comes from the model, so only word characters are kept in the tag attribute.
    """
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("<", "\\u003c").replace(">", "\\u003e")
    name = re.sub(r"\W", "", tool)[:40] or "unknown"
    return f'<tool_result tool="{name}">{payload}</tool_result>'


def _not_proposed(data: dict) -> dict:
    """What the model sees when a proposal is dropped: no proposal, the job's current status, and why."""
    current = data.get("current_status")
    state = f"is marked as {current}" if current else "is not in your applications"
    return {"proposed_action": None, "posting_id": data.get("posting_id"), "current_status": current,
            "not_proposed": f"{data.get('job', 'This job')} {state}. Nothing was proposed: the question "
                            "does not ask for a change."}


def write_requested(session: Session, question: str, action: dict) -> bool:
    """True only when the question asks for THIS change: a write verb, the proposed status and the job.

    The job counts as named when the question has a word of its title or company, or its id ("#12",
    "job 12"). "Which jobs should I apply to?" names no job, so a proposal on it is dropped. A question
    about the current state ("Did I mark the CAD Technician job as applied?") asks for a fact, so it is
    dropped too. Anything that passes is still only a proposal: nothing is written until the user clicks
    Approve.
    """
    from ai.tools import names_posting

    args = action.get("args") or {}
    status_words = STATUS_INTENT.get(args.get("status", ""))
    posting = session.get(Posting, args.get("posting_id") or 0)
    if STATE_QUESTION.search(question):
        return False
    return bool(WRITE_INTENT.search(question) and status_words and status_words.search(question)
                and posting is not None and names_posting(question, posting))


def claims_done(sentence: str) -> bool:
    """True when the sentence says a change is already made (see CLAIM and WEAK_CLAIM)."""
    sentence = sentence.replace("\u2019", "'")  # "It\u2019s applied" reads like "It's applied"
    if CLAIM.search(sentence):
        return True
    return bool(WEAK_CLAIM.search(sentence)) and not FUTURE_OR_PROPOSAL.search(sentence)


def guard_claims(answer: str, proposed: dict) -> tuple[str, bool]:
    """Remove every sentence that claims the proposed change is done, and end the answer with PROPOSED_TEXT.

    Returns (text, changed); `changed` is True when a claim was removed. Only called when the answer carries a
    proposal: the model may say "I marked it" even though nothing is written until the user presses Approve
    (/v1/agent/approve). PROPOSED_TEXT is said once, as the last sentence, whatever the model wrote.
    """
    sentences = [s for s in re.split(r"(?<=[.!?;])\s+", answer.strip()) if s and s.strip() != PROPOSED_TEXT]
    kept = [s for s in sentences if not claims_done(s)]
    lead = [] if kept else [proposed["summary"]]  # every sentence was a claim: still say what is proposed
    return " ".join(lead + kept + [PROPOSED_TEXT]), len(kept) != len(sentences)


def _fallback_answer(sources: list[Source]) -> str:
    """Answer for a run that used every tool call: only the titles and quotes the tools returned."""
    found = "; ".join(f'{s.title}: "{s.quote}"' if s.quote else s.title for s in sources)
    return f"I used all {MAX_AGENT_STEPS} tool calls before finishing. What the tools found: {found}."


def ask(session: Session, user: User, question: str, provider=None) -> AgentAnswer:
    """Run the tool loop for one question; any provider failure yields the safe no-match answer, not an error.

    Side effects: LLM calls, tool reads, and one committed AgentRun row. A write tool only PROPOSES an action,
    and only when the question asked for it; the proposal is executed later by /v1/agent/approve.
    """
    provider = provider or get_provider()
    start = time.perf_counter()
    steps: list[dict] = []
    tools_used: list[ToolCall] = []
    sources: dict[int, Source] = {}
    proposed: dict | None = None
    observations: list[str] = []
    final: AgentStep | None = None
    exhausted = False
    prompt = load_prompt("agent_system")

    for step_no in range(MAX_AGENT_STEPS + 1):
        values = {"tools": tools_prompt(), "tool_results": "\n".join(observations) or "(no tool called yet)",
                  "question": question}
        try:
            step = complete_json("agent_system", values, AgentStep, purpose="agent", session=session,
                                 provider=provider)
        except LLMError as e:
            steps.append({"error": str(e)[:300]})
            break
        except Exception as e:  # noqa: BLE001 - a broken provider gives the safe answer, never a 500
            steps.append({"error": f"provider failed: {type(e).__name__}"})  # type only: no prompt text
            break
        if step.action == "final":
            final = step
            break
        if step_no == MAX_AGENT_STEPS:
            steps.append({"stopped": f"reached {MAX_AGENT_STEPS} tool calls"})
            exhausted = True
            break
        if step.tool not in TOOLS:
            observations.append(_observation(str(step.tool), {"error": f"unknown tool; use one of {TOOLS}"}))
            steps.append({"tool": step.tool, "error": "unknown tool"})
            continue
        args = {k: v for k, v in step.args.items() if k != "user_id"}
        result = run_tool(session, user, step.tool, args)
        tools_used.append(ToolCall(tool=step.tool, args=args, why=step.why or "No reason given."))
        steps.append({"tool": step.tool, "args": args, "why": step.why, "n_sources": len(result.sources)})
        for s in result.sources:
            sources.setdefault(s.id, s)
        if result.proposed_action and step.tool in WRITE_TOOLS:
            if write_requested(session, question, result.proposed_action):
                proposed = result.proposed_action
            else:
                steps.append({"blocked": "write proposed without a user request"})
                result.data = _not_proposed(result.data)
        observations.append(_observation(step.tool, result.data))

    answer_text = (final.answer if final else "").strip()
    if proposed and not answer_text:  # stopped before a final step: still say what is waiting for approval
        answer_text = proposed["summary"]  # guard_claims below adds PROPOSED_TEXT
    if proposed and answer_text:
        answer_text, guarded = guard_claims(answer_text, proposed)
        if guarded:
            steps.append({"guard": "a 'change is made' claim was replaced: the change waits for Approve"})
    if exhausted and not answer_text and sources and int(prompt.version) >= FALLBACK_FROM_VERSION:
        answer_text = _fallback_answer(list(sources.values())[:5])  # cited below: the same 5 sources
        steps.append({"fallback": "answer built from the tool sources"})
    cited = [sources[i] for i in (final.source_ids if final else []) if i in sources]
    if not cited and answer_text:
        cited = list(sources.values())[:5]
    no_match = (not answer_text or not cited) and proposed is None
    answer = AgentAnswer(
        answer=NO_MATCH_TEXT if no_match else answer_text, tools_used=tools_used,
        sources=[] if no_match else cited, no_match=no_match,
        confidence="low" if no_match else (final.confidence if final else "low"), proposed_action=proposed)

    run = AgentRun(user_id=user.id, question=question, steps=steps, answer={}, prompt_version=prompt.version,
                   provider=provider.name, model=provider.model, latency_ms=int((time.perf_counter() - start) * 1000))
    session.add(run)
    session.flush()
    answer.run_id = run.id
    if answer.proposed_action:
        answer.proposed_action = {**answer.proposed_action, "run_id": run.id}
    run.answer = {**answer.model_dump(mode="json"), "executed": False}
    session.commit()
    _log_run(run, steps, tools_used, answer, len(question))
    return answer


def _log_run(run: AgentRun, steps: list[dict], tools_used: list[ToolCall], answer: AgentAnswer,
             question_chars: int) -> None:
    """agent.ask: tool names, the proposed action's type, the guards that fired, errors by type. Never the
    question, the tool arguments or the answer (they hold the user's words and posting text)."""
    action = answer.proposed_action or {}
    guards = [g for st in steps for g in ("blocked", "stopped", "fallback") if g in st]
    guards += ["unknown_tool" for st in steps if st.get("error") == "unknown tool"]
    guards += ["claim_guard" for st in steps if "guard" in st]  # guard_claims replaced a "change is made" claim
    log_event("agent.ask", level="warning" if any("error" in st and st.get("error") != "unknown tool"
                                                  for st in steps) else "info",
              duration_ms=run.latency_ms, run_id=run.id, prompt_version=run.prompt_version, provider=run.provider,
              model=run.model, question_chars=question_chars, steps_count=len(steps),
              tool_names=[t.tool for t in tools_used], sources_count=len(answer.sources),
              proposed_action_type=_action_type(action) if action else None,
              guards_fired=guards, step_errors=[_error_kind(st["error"]) for st in steps if "error" in st],
              no_match=answer.no_match, confidence=answer.confidence)


def _action_type(action: dict) -> str:
    """'update_application:applied': the kind of write and its target status, nothing the user wrote."""
    return f"{action.get('type', '?')}:{(action.get('args') or {}).get('status', '?')}"


def _error_kind(error: str) -> str:
    """A step error as a short kind: 'provider failed: X' keeps X, an LLMError keeps its provider prefix."""
    if error.startswith("provider failed: "):
        return error
    return error.split(":", 1)[0][:60]


def approve(session: Session, user: User, run_id: int):
    """Execute the proposed action stored on one of the user's agent runs, exactly once. Logged as agent.approve."""
    with timed("agent.approve", run_id=run_id) as log:
        action, app = _approve(session, user, run_id)
        log.update(action_type=_action_type(action), posting_id=action["args"]["posting_id"])
    return action, app


def _approve(session: Session, user: User, run_id: int):
    """The run is claimed with one conditional UPDATE ("set executed where it is not executed yet") in the same
    transaction as the write. Two approves of one run (a double click, two tabs) race on that UPDATE: the
    database lets one of them change the row and the other sees 0 rows changed and gets 409, so the action runs
    once. If the write fails, the transaction rolls back and the run can be approved again.
    """
    from backend.app.schemas import ApplicationCreate
    from backend.app.services.applications import create_or_update

    run = session.get(AgentRun, run_id)
    if run is None or run.user_id != user.id:
        raise AppError(404, "not_found", "Assistant answer not found.")
    action = (run.answer or {}).get("proposed_action")
    if not action:
        raise AppError(400, "nothing_to_approve", "This answer has no action to approve.")
    if run.answer.get("executed"):
        raise AppError(409, "already_approved", "This action was already approved.")
    table = AgentRun.__table__
    executed = table.c.answer["executed"].as_boolean()
    claimed = session.execute(
        update(table)
        .where(table.c.id == run.id, table.c.user_id == user.id, or_(executed.is_(None), executed == false()))
        .values(answer={**run.answer, "executed": True})).rowcount
    if claimed != 1:  # another request approved this run between our read and our UPDATE
        session.rollback()
        raise AppError(409, "already_approved", "This action was already approved.")
    args = action["args"]
    try:  # create_or_update commits the claim and the write together
        app = create_or_update(session, user, ApplicationCreate(posting_id=args["posting_id"], status=args["status"],
                                                                notes=args.get("notes") or ""))
    except Exception:
        session.rollback()  # the claim goes too: the user can press Approve again
        raise
    session.refresh(run)
    return action, app
