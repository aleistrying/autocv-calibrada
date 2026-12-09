"""Applications tracker with validated status transitions and an event log."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.errors import AppError
from backend.app.models import Application, ApplicationEvent, Posting, User
from backend.app.observability import log_event
from backend.app.schemas import (
    ApplicationCreate,
    ApplicationEventOut,
    ApplicationOut,
    ApplicationPatch,
    PostingOut,
)
from backend.app.services.jobs import get_visible_posting

TRANSITIONS: dict[str, set[str]] = {
    "saved": {"applied", "withdrawn"},
    "applied": {"interview", "rejected", "withdrawn"},
    "interview": {"offer", "rejected", "withdrawn"},
    "offer": {"withdrawn"},
    "rejected": {"saved"},
    "withdrawn": {"saved"},
}


def to_out(session: Session, app: Application) -> ApplicationOut:
    """The application with its posting and its status events, oldest first."""
    posting = session.get(Posting, app.posting_id)
    events = session.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app.id)
                             .order_by(ApplicationEvent.at, ApplicationEvent.id)).all()
    return ApplicationOut(id=app.id, posting_id=app.posting_id, status=app.status, notes=app.notes,
                          deadline=app.deadline, created_at=app.created_at, updated_at=app.updated_at,
                          posting=PostingOut.model_validate(posting),
                          events=[ApplicationEventOut.model_validate(e) for e in events])


def list_applications(session: Session, user: User) -> list[ApplicationOut]:
    apps = session.scalars(select(Application).where(Application.user_id == user.id)
                           .order_by(Application.updated_at.desc())).all()
    return [to_out(session, a) for a in apps]


def _own(session: Session, user: User, app_id: int) -> Application:
    app = session.get(Application, app_id)
    if app is None or app.user_id != user.id:
        raise AppError(404, "not_found", "Application not found.")
    return app


def get_application(session: Session, user: User, app_id: int) -> ApplicationOut:
    return to_out(session, _own(session, user, app_id))


def _set_status(session: Session, app: Application, status: str) -> None:
    """Move to `status` if TRANSITIONS allows (409 otherwise), recording an event; same status is a no-op."""
    if status == app.status:
        return
    if status not in TRANSITIONS.get(app.status, set()):
        raise AppError(409, "invalid_transition", f"Can't move from {app.status} to {status}.")
    session.add(ApplicationEvent(application_id=app.id, from_status=app.status, to_status=status))
    log_event("application.status", application_id=app.id, posting_id=app.posting_id, from_status=app.status,
              to_status=status)
    app.status = status


def find_application(session: Session, user: User, posting_id: int) -> Application | None:
    """The user's tracked application for one job, or None (one per user + job: a UNIQUE constraint)."""
    return session.scalar(select(Application).where(Application.user_id == user.id,
                                                    Application.posting_id == posting_id))


def create_or_update(session: Session, user: User, body: ApplicationCreate) -> ApplicationOut:
    """Idempotent: tracking an already tracked job applies the status change instead of duplicating."""
    get_visible_posting(session, user, body.posting_id)
    app = find_application(session, user, body.posting_id)
    if app is None:
        try:
            with session.begin_nested():  # two tabs saving at once: the UNIQUE constraint decides, no 500
                app = Application(user_id=user.id, posting_id=body.posting_id, status=body.status,
                                  notes=body.notes, deadline=body.deadline)
                session.add(app)
                session.flush()
                session.add(ApplicationEvent(application_id=app.id, from_status=None, to_status=body.status))
            log_event("application.status", application_id=app.id, posting_id=app.posting_id, from_status=None,
                      to_status=body.status)
        except IntegrityError:
            app = find_application(session, user, body.posting_id)
            _set_status(session, app, body.status)
    else:
        _set_status(session, app, body.status)
        if body.notes:
            app.notes = body.notes
    session.commit()
    return to_out(session, app)


def patch(session: Session, user: User, app_id: int, body: ApplicationPatch) -> ApplicationOut:
    """Update status (validated), notes and deadline of one of the user's applications; sent fields only."""
    app = _own(session, user, app_id)
    if body.status is not None:
        _set_status(session, app, body.status)
    if body.notes is not None:
        app.notes = body.notes
    if body.deadline is not None:
        app.deadline = body.deadline
    session.commit()
    return to_out(session, app)
