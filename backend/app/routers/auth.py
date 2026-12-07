from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app import auth
from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.schemas import AuthConfigOut, DemoLoginIn, GoogleLoginIn, TokenOut, UserOut
from backend.app.services.demo_data import ensure_demo_user

router = APIRouter(prefix="/v1", tags=["auth"])


@router.get("/auth/config", response_model=AuthConfigOut)
def auth_config() -> AuthConfigOut:
    s = get_settings()
    return AuthConfigOut(google_client_id=s.GOOGLE_CLIENT_ID, demo_login=s.DEMO_LOGIN, dev_mode=s.DEV_MODE,
                         rerank_enabled=s.LLM_RERANK_ENABLED)


@router.post("/auth/google", response_model=TokenOut)
def google_login(body: GoogleLoginIn, session: Session = Depends(get_session)) -> TokenOut:
    info = auth.verify_google_id_token(body.id_token)
    auth.check_invited(info["email"])
    user = auth.upsert_google_user(session, info)
    return TokenOut(access_token=auth.create_token(user), user=UserOut.model_validate(user))


@router.post("/auth/demo", response_model=TokenOut)
def demo_login(body: DemoLoginIn, session: Session = Depends(get_session)) -> TokenOut:
    if not get_settings().DEMO_LOGIN:
        raise AppError(403, "demo_disabled", "Demo login is turned off.")
    user = ensure_demo_user(session, body.user)
    return TokenOut(access_token=auth.create_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(auth.current_user)) -> UserOut:
    return UserOut.model_validate(user)
