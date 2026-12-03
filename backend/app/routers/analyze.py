from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.schemas import AnalyzeIn, AnalyzeOut, PostingDetailOut
from backend.app.services.jobs import analyze_private

router = APIRouter(prefix="/v1", tags=["analyze"])


@router.post("/analyze", response_model=AnalyzeOut, status_code=201)
def analyze(body: AnalyzeIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Private score for a pasted job description. Stored with scope=private: only this user can see it."""
    posting, match = analyze_private(session, user, body.text, body.title, body.company)
    return AnalyzeOut(posting=PostingDetailOut.model_validate(posting), match=match)
