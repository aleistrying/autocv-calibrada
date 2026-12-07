"""Preferences onboarding: prefilled answers for each step. Saving still goes through PUT /v1/profile."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.schemas import PreferencesSuggestOut
from backend.app.services import preferences_suggest as svc

router = APIRouter(prefix="/v1/preferences", tags=["preferences"])


@router.get("/suggest", response_model=PreferencesSuggestOut)
def suggest(user: User = Depends(current_user), session: Session = Depends(get_session)) -> PreferencesSuggestOut:
    """Read-only: suggestions from the user's saved preferences, confirmed facts and the public catalog."""
    out = svc.suggest(session, user)
    session.commit()  # get_preferences may have created the empty row
    return out
