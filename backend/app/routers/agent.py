"""Assistant ("Ask") endpoints: a tool-using answer, and approval of the write it proposes. Logic in ai/agent.py."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ai import agent
from ai.contracts import AgentAnswer
from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.ratelimit import llm_quota_for
from backend.app.schemas import AgentApproveIn, AgentApproveOut, AgentAskIn

router = APIRouter(prefix="/v1/agent", tags=["agent"])


@router.post("/ask", response_model=AgentAnswer)
def ask(body: AgentAskIn, user: User = Depends(llm_quota_for("agent")), session: Session = Depends(get_session)):
    """Answer with tools; shows tools_used (with why) and sources. Writes come back as proposed_action."""
    return agent.ask(session, user, body.question)


@router.post("/approve", response_model=AgentApproveOut)
def approve(body: AgentApproveIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Execute the proposed_action stored on the user's agent run `run_id` (once)."""
    action, app = agent.approve(session, user, body.run_id)
    # "done" is set by ai/tools.py since fix/frontend-ux-leftovers; older runs only have the summary.
    message = action.get("done") or action["summary"].replace("Mark", "Marked", 1)
    return AgentApproveOut(ok=True, message=message, application=app)
