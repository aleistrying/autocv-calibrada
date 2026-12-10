"""Self-service deletion for the signed-in user: `DELETE /v1/me/data` and `DELETE /v1/me`.

Both act only on the caller (no user id in the path), need {"confirm": "DELETE"} in the body, and run in one
transaction (services/account.py). The per-user request rate and the demo write policy apply like any other write."""

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.services import account as svc

router = APIRouter(prefix="/v1/me", tags=["account"])


class ConfirmIn(BaseModel):
    confirm: str | None = None


@router.delete("/data", status_code=204)
def delete_my_data(body: ConfirmIn | None = None, user: User = Depends(current_user),
                   session: Session = Depends(get_session)):
    """Delete everything the user uploaded or generated (CVs and files, facts, matches, preferences, applications,
    feedback, assistant runs, private jobs...). The account and its sign-in stay; the next screen is a fresh start."""
    svc.check_confirmation(body.confirm if body else None)
    svc.check_not_shared_demo(user)
    svc.audit("data_deleted", user.id, svc.delete_user_data(session, user))
    return Response(status_code=204)


@router.delete("", status_code=204)
def delete_my_account(body: ConfirmIn | None = None, user: User = Depends(current_user),
                      session: Session = Depends(get_session)):
    """Delete the data above and the account itself. The caller's token stops working at once (unknown user)."""
    svc.check_confirmation(body.confirm if body else None)
    svc.check_not_shared_demo(user)
    svc.audit("account_deleted", user.id, svc.delete_account(session, user))
    return Response(status_code=204)
