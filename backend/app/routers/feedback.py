from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import AgentRun, Feedback, User
from backend.app.schemas import FeedbackIn, FeedbackOut
from backend.app.services.jobs import get_visible_posting

router = APIRouter(prefix="/v1", tags=["feedback"])


@router.post("/feedback", response_model=FeedbackOut, status_code=201)
def feedback(body: FeedbackIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """target_id is the POSTING id for target_type=match, and the agent run id for agent_answer."""
    if body.target_type == "match":
        get_visible_posting(session, user, body.target_id)
    else:
        run = session.get(AgentRun, body.target_id)
        if run is None or run.user_id != user.id:
            from backend.app.errors import AppError

            raise AppError(404, "not_found", "Assistant answer not found.")
    row = Feedback(user_id=user.id, **body.model_dump())
    session.add(row)
    session.commit()
    return FeedbackOut(id=row.id)
