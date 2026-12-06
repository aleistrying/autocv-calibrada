"""The assistant: plain-Python loop over a prompted-JSON tool protocol (works with every provider).

Each step the model returns {"action":"tool",...} or {"action":"final",...}. At most 4 tool calls.
The user comes from the API token and is injected into every tool. Writes are only PROPOSED;
/v1/agent/approve executes them. With no sources the answer is the fixed NO_MATCH_TEXT.
"""

from __future__ import annotations

import json
import re
import time
from typing import Literal

from pydantic import BaseModel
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
from backend.app.models import AgentRun, User

WRITE_INTENT = re.compile(r"\b(mark|set|move|change|update|save|track|withdraw|applied|apply)\b", re.I)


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


def ask(session: Session, user: User, question: str, provider=None) -> AgentAnswer:
    provider = provider or get_provider()
    start = time.perf_counter()
    steps: list[dict] = []
    tools_used: list[ToolCall] = []
    sources: dict[int, Source] = {}
    proposed: dict | None = None
    observations: list[str] = []
    final: AgentStep | None = None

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
            if WRITE_INTENT.search(question):
                proposed = result.proposed_action
            else:
                steps.append({"blocked": "write proposed without a user request"})
        observations.append(_observation(step.tool, result.data))

    answer_text = (final.answer if final else "").strip()
    if proposed and not answer_text:  # stopped before a final step: still say what is waiting for approval
        answer_text = f"{proposed['summary']} Approve it to make the change."
    cited = [sources[i] for i in (final.source_ids if final else []) if i in sources]
    if not cited and answer_text:
        cited = list(sources.values())[:5]
    no_match = (not answer_text or not cited) and proposed is None
    answer = AgentAnswer(
        answer=NO_MATCH_TEXT if no_match else answer_text, tools_used=tools_used,
        sources=[] if no_match else cited, no_match=no_match,
        confidence="low" if no_match else (final.confidence if final else "low"), proposed_action=proposed)

    prompt = load_prompt("agent_system")
    run = AgentRun(user_id=user.id, question=question, steps=steps, answer={}, prompt_version=prompt.version,
                   provider=provider.name, model=provider.model, latency_ms=int((time.perf_counter() - start) * 1000))
    session.add(run)
    session.flush()
    answer.run_id = run.id
    if answer.proposed_action:
        answer.proposed_action = {**answer.proposed_action, "run_id": run.id}
    run.answer = {**answer.model_dump(mode="json"), "executed": False}
    session.commit()
    return answer


def approve(session: Session, user: User, run_id: int):
    """Execute the proposed action stored on one of the user's agent runs (once)."""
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
    args = action["args"]
    app = create_or_update(session, user, ApplicationCreate(posting_id=args["posting_id"], status=args["status"],
                                                            notes=args.get("notes") or ""))
    run.answer = {**run.answer, "executed": True}
    session.commit()
    return action, app
