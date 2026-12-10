"""Sign-in routes (email + password, Google, demo), `/me` and the public auth config the login page reads."""

from contextlib import contextmanager

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ai.llm import describe_ai
from backend.app import auth, guardrails, ratelimit
from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.observability import bind, log_event
from backend.app.schemas import (
    AIInfoOut,
    AuthConfigOut,
    DemoLoginIn,
    GoogleLoginIn,
    PasswordLoginIn,
    PasswordRegisterIn,
    TokenOut,
    UserOut,
)
from backend.app.services.demo_data import create_guest_user, ensure_demo_user

router = APIRouter(prefix="/v1", tags=["auth"])


@router.get("/auth/config", response_model=AuthConfigOut)
def auth_config() -> AuthConfigOut:
    """Public: which sign-in methods and Lab/AI features this server has turned on."""
    s = get_settings()
    return AuthConfigOut(google_client_id=s.GOOGLE_CLIENT_ID, demo_login=s.DEMO_LOGIN, dev_mode=s.DEV_MODE,
                         rerank_enabled=s.LLM_RERANK_ENABLED, password_login=s.PASSWORD_LOGIN,
                         ai=AIInfoOut(**describe_ai()))


def _token(user: User) -> TokenOut:
    return TokenOut(access_token=auth.create_token(user), user=UserOut.model_validate(user))


@contextmanager
def _logged(method: str, action: str = "login"):
    """One auth.login / auth.register event per attempt: method, outcome, the failure code. Never the email,
    the password or the token."""
    try:
        yield
    except AppError as e:
        log_event(f"auth.{action}", level="warning", method=method, ok=False, error_code=e.code)
        raise
    log_event(f"auth.{action}", method=method, ok=True)


def _signed_in(user: User) -> TokenOut:
    """The token, and the user's id on this request's log lines."""
    bind(user_id=user.id)
    return _token(user)


@router.post("/auth/register", response_model=TokenOut, status_code=201)
def register(body: PasswordRegisterIn, request: Request, session: Session = Depends(get_session)) -> TokenOut:
    """Create an email + password account and sign it in. A new account has no CV yet, so it starts empty."""
    with _logged("password", "register"):
        auth.check_password_login_enabled()
        guardrails.check_signup(session, request)
        return _signed_in(auth.register_password_user(session, body.email, body.password, body.display_name))


@router.post("/auth/login", response_model=TokenOut)
def password_login(body: PasswordLoginIn, request: Request, session: Session = Depends(get_session)) -> TokenOut:
    """One answer for a wrong password and an unknown email, so the form does not reveal who has an account.

    Failed attempts are counted per email + client address and per client address (backend/app/ratelimit.py)."""
    with _logged("password"):
        auth.check_password_login_enabled()
        ip = request.client.host if request.client else ""
        ratelimit.check_login_attempts(body.email, ip)
        user = auth.authenticate_password(session, body.email, body.password)
        if user is None:
            ratelimit.record_login_failure(body.email, ip)
            raise AppError(401, "invalid_credentials", "Email or password is wrong.")
        auth.check_invited(user.email)
        return _signed_in(user)


@router.post("/auth/google", response_model=TokenOut)
def google_login(body: GoogleLoginIn, session: Session = Depends(get_session)) -> TokenOut:
    """Sign in with a Google ID token; creates the user on first sign-in."""
    with _logged("google"):
        info = auth.verify_google_id_token(body.id_token)
        auth.check_invited(info["email"])
        return _signed_in(auth.upsert_google_user(session, info))


@router.post("/auth/demo", response_model=TokenOut)
def demo_login(body: DemoLoginIn, request: Request, session: Session = Depends(get_session)) -> TokenOut:
    """Sign in as a demo persona, or as a fresh guest with `user=\"new\"`. 403 unless DEMO_LOGIN is on."""
    with _logged(f"demo_{'guest' if body.user == 'new' else 'persona'}"):
        if not get_settings().DEMO_LOGIN:
            raise AppError(403, "demo_disabled", "Demo login is turned off.")
        if body.user == "new":
            guardrails.check_signup(session, request)
        user = create_guest_user(session) if body.user == "new" else ensure_demo_user(session, body.user)
        return _signed_in(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(auth.current_user)) -> UserOut:
    return UserOut.model_validate(user)
