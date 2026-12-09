"""Preferences onboarding: prefilled answers for each step, and "done" so it (and the Radar's tour) shows once
per user; "Roles you might also fit" (suggested titles: list, AI refresh, accept, dismiss).
Saving the answers still goes through PUT /v1/profile."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.observability import log_event
from backend.app.ratelimit import llm_quota
from backend.app.schemas import PreferencesSuggestOut, SuggestedTitleOut, SuggestedTitlesOut
from backend.app.services import preferences_suggest as svc
from backend.app.services import roles
from backend.app.services.jobs import get_preferences

router = APIRouter(prefix="/v1/preferences", tags=["preferences"])


@router.get("/suggest", response_model=PreferencesSuggestOut)
def suggest(user: User = Depends(current_user), session: Session = Depends(get_session)) -> PreferencesSuggestOut:
    """Read-only: suggestions from the user's saved preferences, confirmed facts and the public catalog."""
    out = svc.suggest(session, user)
    session.commit()  # get_preferences may have created the empty row
    return out


@router.post("/onboarded", status_code=204)
def onboarded(user: User = Depends(current_user), session: Session = Depends(get_session)) -> Response:
    """The user finished or skipped the onboarding: remember it on the server, so no other browser shows it again.
    Idempotent: the first time is kept."""
    prefs = get_preferences(session, user)
    if prefs.onboarded_at is None:
        prefs.onboarded_at = datetime.now(UTC)
        log_event("preferences.onboarded")
    session.commit()
    return Response(status_code=204)


@router.post("/tour-seen", status_code=204)
def tour_seen(user: User = Depends(current_user), session: Session = Depends(get_session)) -> Response:
    """The user saw the Radar's spotlight tour (finished, skipped or closed): no browser starts it on its own again.
    Replaying it from the header still works. Idempotent: the first time is kept."""
    prefs = get_preferences(session, user)
    if prefs.tour_seen_at is None:
        prefs.tour_seen_at = datetime.now(UTC)
        log_event("preferences.tour_seen")
    session.commit()
    return Response(status_code=204)


@router.get("/roles", response_model=SuggestedTitlesOut)
def suggested_roles(user: User = Depends(current_user), session: Session = Depends(get_session)) -> SuggestedTitlesOut:
    """The caller's open and accepted suggested roles; tops up open ones from the role taxonomy (no LLM)."""
    out = roles.list_roles(session, user)
    session.commit()
    return out


@router.post("/roles/refresh", response_model=SuggestedTitlesOut)
def refresh_roles(user: User = Depends(llm_quota), session: Session = Depends(get_session)) -> SuggestedTitlesOut:
    """Ask the LLM to re-rank and extend the open suggestions (ROLE_SUGGEST_LLM; 409 when off). Counts as one AI
    request for the usage limits; on a model failure the taxonomy's suggestions stay."""
    out = roles.refresh_with_llm(session, user)
    session.commit()
    return out


@router.post("/roles/{suggestion_id}/{action}", response_model=SuggestedTitleOut)
def decide_role(suggestion_id: int, action: Literal["accept", "dismiss"], user: User = Depends(current_user),
                session: Session = Depends(get_session)) -> SuggestedTitleOut:
    """Accept (joins the target titles for matching and the daily search) or dismiss (never suggested again)."""
    out = roles.set_status(session, user, suggestion_id, "accepted" if action == "accept" else "dismissed")
    session.commit()
    return out

