"""Profile routes: preferences, CV upload and the user's facts. Every route is scoped to the signed-in user."""

from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.ratelimit import llm_quota_for
from backend.app.schemas import CVUploadOut, FactOut, FactPatch, ProfileOut, ProfilePut
from backend.app.services import profile as svc

router = APIRouter(prefix="/v1/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(current_user), session: Session = Depends(get_session)) -> ProfileOut:
    return svc.get_profile(session, user)


@router.put("", response_model=ProfileOut)
def put_profile(body: ProfilePut, user: User = Depends(current_user),
                session: Session = Depends(get_session)) -> ProfileOut:
    """Save preferences and/or new facts, then rescore the user's matches."""
    return svc.update_profile(session, user, body)


@router.post("/cv", response_model=CVUploadOut, status_code=201)
async def upload_cv(file: UploadFile = File(...), user: User = Depends(llm_quota_for("upload")),
                    session: Session = Depends(get_session)) -> CVUploadOut:
    """PDF or DOCX, <= 20 MiB, <= 20 pages. Returns new UNCONFIRMED facts for the user to review."""
    return await svc.upload_cv(session, user, file)


@router.patch("/facts/{fact_id}", response_model=FactOut)
def patch_fact(fact_id: int, body: FactPatch, user: User = Depends(current_user),
               session: Session = Depends(get_session)) -> FactOut:
    """Edit one of the user's facts (only the fields sent); re-embeds it. Dates are validated."""
    return svc.patch_fact(session, user, fact_id, body)


@router.delete("/facts/{fact_id}", status_code=204)
def delete_fact(fact_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Delete one of the user's facts."""
    svc.delete_fact(session, user, fact_id)
    return Response(status_code=204)
