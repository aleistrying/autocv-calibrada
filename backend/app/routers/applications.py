"""Applications tracker routes; every route is scoped to the signed-in user. Rules in services/applications.py."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.schemas import ApplicationCreate, ApplicationOut, ApplicationPatch
from backend.app.services import applications as svc

router = APIRouter(prefix="/v1/applications", tags=["applications"])


@router.get("", response_model=list[ApplicationOut])
def list_apps(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return svc.list_applications(session, user)


@router.post("", response_model=ApplicationOut, status_code=201)
def create(body: ApplicationCreate, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Idempotent per (user, posting): tracking a tracked job applies the status change."""
    return svc.create_or_update(session, user, body)


@router.get("/{app_id}", response_model=ApplicationOut)
def get_one(app_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return svc.get_application(session, user, app_id)


@router.patch("/{app_id}", response_model=ApplicationOut)
def update(app_id: int, body: ApplicationPatch, user: User = Depends(current_user),
           session: Session = Depends(get_session)):
    """Invalid status transitions return 409 invalid_transition."""
    return svc.patch(session, user, app_id, body)
