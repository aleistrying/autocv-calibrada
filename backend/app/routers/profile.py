from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.ratelimit import llm_quota
from backend.app.schemas import CVUploadOut, FactOut, FactPatch, ProfileOut, ProfilePut
from backend.app.services import profile as svc

router = APIRouter(prefix="/v1/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(current_user), session: Session = Depends(get_session)) -> ProfileOut:
    return svc.get_profile(session, user)


@router.put("", response_model=ProfileOut)
def put_profile(body: ProfilePut, user: User = Depends(current_user),
                session: Session = Depends(get_session)) -> ProfileOut:
    return svc.update_profile(session, user, body)


@router.post("/cv", response_model=CVUploadOut, status_code=201)
async def upload_cv(file: UploadFile = File(...), user: User = Depends(llm_quota),
                    session: Session = Depends(get_session)) -> CVUploadOut:
    """PDF or DOCX, <= 10 MiB, <= 20 pages. Returns new UNCONFIRMED facts for the user to review."""
    return await svc.upload_cv(session, user, file)


@router.patch("/facts/{fact_id}", response_model=FactOut)
def patch_fact(fact_id: int, body: FactPatch, user: User = Depends(current_user),
               session: Session = Depends(get_session)) -> FactOut:
    return svc.patch_fact(session, user, fact_id, body)


@router.delete("/facts/{fact_id}", status_code=204)
def delete_fact(fact_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    svc.delete_fact(session, user, fact_id)
    return Response(status_code=204)
