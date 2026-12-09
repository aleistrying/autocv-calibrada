"""Lab endpoint that serves stored eval run metrics. Admin-only."""

from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth import admin_user
from backend.app.db import get_session
from backend.app.models import EvalRunRow, User
from backend.app.schemas import EvalRunOut

router = APIRouter(prefix="/v1/evals", tags=["evals"])


@router.get("/runs", response_model=list[EvalRunOut])
def eval_runs(suite: Literal["matching", "agent", "extraction", "retrieval", "judge_agreement"] | None = None,
              limit: int = 1000, _: User = Depends(admin_user), session: Session = Depends(get_session)):
    """Metric history for the Lab page, oldest first (the order the line charts need). Lab access rules: admin_user."""
    stmt = select(EvalRunRow).order_by(EvalRunRow.created_at, EvalRunRow.id)
    if suite:
        stmt = stmt.where(EvalRunRow.suite == suite)
    return session.scalars(stmt.limit(min(limit, 5000))).all()
