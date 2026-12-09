"""Unauthenticated liveness probe used by containers and uptime checks."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from ai.redact import redaction_mode
from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.schemas import HealthOut
from ml.score import active_scorer_name

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health(request: Request, session: Session = Depends(get_session)) -> HealthOut:
    """Liveness + what this instance is configured to use. Never calls a paid provider."""
    s = get_settings()
    try:
        session.execute(text("SELECT 1"))
        db = session.get_bind().dialect.name
    except Exception as e:  # noqa: BLE001
        db = f"error: {type(e).__name__}"
    scheduler = getattr(request.app.state, "scheduler", None)
    return HealthOut(status="ok" if not db.startswith("error") else "degraded", db=db, embedder=s.EMBED_PROVIDER,
                     llm_provider=s.LLM_PROVIDER, llm_model=s.LLM_MODEL or "-",
                     scheduler="running" if scheduler else "disabled", active_scorer=active_scorer_name(),
                     redaction=redaction_mode())
