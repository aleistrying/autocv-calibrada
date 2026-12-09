"""Thumbs up/down on a match or an assistant answer."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import AgentRun, Feedback, User, utcnow
from backend.app.schemas import FeedbackIn, FeedbackOut
from backend.app.services.jobs import get_visible_posting

router = APIRouter(prefix="/v1", tags=["feedback"])


@router.post("/feedback", response_model=FeedbackOut, status_code=201)
def feedback(body: FeedbackIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """target_id is the POSTING id for target_type=match, and the agent run id for agent_answer.

    Upsert: the latest vote per user + item is kept, so a double click or a changed mind is one row."""
    if body.target_type == "match":
        get_visible_posting(session, user, body.target_id)
    else:
        run = session.get(AgentRun, body.target_id)
        if run is None or run.user_id != user.id:
            from backend.app.errors import AppError

            raise AppError(404, "not_found", "Assistant answer not found.")
    # One vote per user and item: voting again (the same or the other way) replaces the earlier vote and keeps its id.
    row = session.scalar(select(Feedback).where(Feedback.user_id == user.id, Feedback.target_type == body.target_type,
                                                Feedback.target_id == body.target_id).order_by(Feedback.id.desc()))
    if row is None:
        row = Feedback(user_id=user.id, **body.model_dump())
        session.add(row)
    else:
        row.value, row.comment, row.created_at = body.value, body.comment, utcnow()
    session.commit()
    return FeedbackOut(id=row.id)
