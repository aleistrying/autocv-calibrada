""""Roles you might also fit": suggested titles per user, from the role taxonomy and optionally the LLM.

`list_roles` tops up the user's open suggestions from the taxonomy (ml/roles.py, offline) and lists them;
`refresh_with_llm` asks the model (ai/roles.py) through the redacted profile summary, falling back to the taxonomy;
`set_status` accepts or dismisses one of the user's own rows. Dismissed rows are kept, so a dismissed title is
never suggested again; accepted titles join the target titles for scoring and the daily ingest queries.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import Fact, SuggestedTitle, User
from backend.app.observability import log_event
from backend.app.schemas import SuggestedTitleOut, SuggestedTitlesOut
from backend.app.services.jobs import get_preferences, profile_view
from backend.app.services.preferences_suggest import GENERIC_EXPERIENCE, clean_title
from ml.roles import MAX_SUGGESTIONS, covered, suggest_roles, title_key

STATUSES = {"accepted", "dismissed"}


def _rows(session: Session, user: User) -> list[SuggestedTitle]:
    return list(session.scalars(select(SuggestedTitle).where(SuggestedTitle.user_id == user.id)
                                .order_by(SuggestedTitle.id)))


def _inputs(session: Session, user: User) -> tuple[list[str], list[str]]:
    """(confirmed skill values, titles the user already has: target titles and past roles)."""
    facts = session.scalars(select(Fact).where(Fact.user_id == user.id, Fact.confirmed.is_(True))
                            .order_by(Fact.id)).all()
    skills = [f.value for f in facts if f.kind == "skill"]
    past = [clean_title(f.value) for f in facts
            if f.kind == "experience" and f.value.lower() not in GENERIC_EXPERIENCE]
    return skills, [*(get_preferences(session, user).target_titles or []), *past]


def _open(rows: list[SuggestedTitle], known: list[str]) -> list[SuggestedTitle]:
    """Open suggestions the user has not since typed in as a target title themselves."""
    return [r for r in rows if r.status == "suggested" and not covered(r.title, known)]


def _add(session: Session, user: User, title: str, why: str, source: str) -> SuggestedTitle:
    row = SuggestedTitle(user_id=user.id, title=title[:120], title_key=title_key(title)[:120], source=source,
                         status="suggested", why=why[:300])
    session.add(row)
    return row


def top_up(session: Session, user: User) -> int:
    """Add taxonomy suggestions until the user has MAX_SUGGESTIONS open ones. Returns how many were added.

    Never adds a title that has a row already (suggested, accepted or dismissed) or that the user has."""
    rows = _rows(session, user)
    skills, known = _inputs(session, user)
    room = MAX_SUGGESTIONS - len(_open(rows, known))
    if room <= 0:
        return 0
    added = 0
    for s in suggest_roles(skills, known, excluded=[r.title for r in rows], limit=room):
        try:
            # Two first loads at once (two tabs) would add the same titles: the loser skips that row.
            with session.begin_nested():
                _add(session, user, s.title, s.why, "taxonomy")
            added += 1
        except IntegrityError:
            continue
    return added


def list_roles(session: Session, user: User) -> SuggestedTitlesOut:
    """Open suggestions (topped up from the taxonomy) then accepted ones. Writes new rows; the caller commits."""
    top_up(session, user)
    rows = _rows(session, user)
    _, known = _inputs(session, user)
    items = _open(rows, known) + [r for r in rows if r.status == "accepted"]
    return SuggestedTitlesOut(items=[SuggestedTitleOut.model_validate(r) for r in items],
                              llm_available=get_settings().ROLE_SUGGEST_LLM)


def refresh_with_llm(session: Session, user: User) -> SuggestedTitlesOut:
    """Ask the LLM to re-rank and extend the open suggestions (only when ROLE_SUGGEST_LLM is on).

    The open taxonomy rows are the candidates; the model's validated titles replace them in its order. On any
    failure the taxonomy rows stay as they were. Accepted and dismissed rows are never touched."""
    from ai.rerank import profile_summary
    from ai.roles import refine

    if not get_settings().ROLE_SUGGEST_LLM:
        raise AppError(409, "llm_off", "AI role suggestions are turned off on this server.")
    top_up(session, user)
    rows = _rows(session, user)
    skills, known = _inputs(session, user)
    open_rows = _open(rows, known)
    decided = [r.title for r in rows if r.status != "suggested"]
    candidates = [r.title for r in open_rows]
    # Taxonomy candidates beyond the open ones give the model more to choose from; the user's titles are skipped.
    candidates += [s.title for s in suggest_roles(skills, known, excluded=[r.title for r in rows])]
    ideas = refine(profile_summary(profile_view(session, user)), candidates, [*known, *decided], session=session)
    log_event("roles.refresh_llm", candidates_count=len(candidates), ideas_count=len(ideas or []),
              fallback=ideas is None)
    if ideas:
        for r in open_rows:
            session.delete(r)
        session.flush()
        for idea in ideas:
            in_taxonomy = idea.title in candidates
            _add(session, user, idea.title, idea.why, "taxonomy" if in_taxonomy else "llm")
        session.flush()
    return list_roles(session, user)


def set_status(session: Session, user: User, suggestion_id: int, status: str) -> SuggestedTitleOut:
    """Accept or dismiss one of the user's own suggestions. Another user's id is a 404, like a missing one."""
    if status not in STATUSES:
        raise AppError(422, "validation_error", f"status must be one of {sorted(STATUSES)}")
    row = session.scalar(select(SuggestedTitle).where(SuggestedTitle.id == suggestion_id,
                                                      SuggestedTitle.user_id == user.id))
    if row is None:
        raise AppError(404, "not_found", "Suggestion not found.")
    row.status = status
    session.flush()
    log_event("roles.status", suggestion_id=row.id, status=status, source=row.source)
    return SuggestedTitleOut.model_validate(row)
