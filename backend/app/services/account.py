"""Self-service deletion: wipe everything a user owns ("Delete my data"), or the account too ("Delete my account").

The tables are found from the models, not listed by hand: a table is the user's when it has a `user_id` or
`owner_user_id` column, or when a foreign key points at one of the user's tables (application_events ->
applications, posting_chunks -> the user's private postings). A table added later with a `user_id` is covered
without touching this file. Children are deleted before parents (`sorted_tables` in reverse), in one transaction.
Shared rows (public postings, the embedding cache, LLM-call metadata) hold nothing of the user and stay.
"""

from __future__ import annotations

import shutil

from sqlalchemy import Table, delete, select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db import Base
from backend.app.errors import AppError
from backend.app.models import User
from backend.app.observability import log_event
from backend.app.services import ranking

OWNER_COLUMNS = ("user_id", "owner_user_id")
CONFIRM_WORD = "DELETE"


def check_confirmation(confirm: str | None) -> None:
    """400 `confirmation_required` unless the body carried exactly {"confirm": "DELETE"}."""
    if confirm != CONFIRM_WORD:
        raise AppError(400, "confirmation_required", f'Send {{"confirm": "{CONFIRM_WORD}"}} to confirm.')


def check_not_shared_demo(user: User) -> None:
    """403 for Ana and Ben (auth_provider "demo"): shared accounts every visitor signs in to. "New user (demo)"
    guests are private, throwaway accounts and may delete theirs."""
    if user.is_demo and user.auth_provider == "demo":
        raise AppError(403, "demo_account_protected",
                       f"{user.display_name} is a shared demo account and can't be deleted. "
                       "Continue as a new user to try it with your own data.")


def _owned_tables() -> list[tuple[Table, str | tuple[str, str, str]]]:
    """Every user-owned table, children first, with how to find the user's rows: the owner column's name, or a
    (foreign key column, parent table, parent key column) tuple for a table reached through an owned parent."""
    owner: dict[str, str] = {}  # table name -> owner column name
    for table in Base.metadata.sorted_tables:
        if table.name == User.__tablename__:
            continue
        col = next((c for c in OWNER_COLUMNS if c in table.c), None)
        if col:
            owner[table.name] = col
    # Tables that only reach the user through a parent (to a fixed point: grandchildren too).
    via: dict[str, tuple[str, str, str]] = {}  # table -> (own fk column, parent table, parent pk column)
    changed = True
    while changed:
        changed = False
        for table in Base.metadata.sorted_tables:
            if table.name in owner or table.name in via or table.name == User.__tablename__:
                continue
            for fk in table.foreign_keys:
                parent = fk.column.table.name
                if parent in owner or parent in via:
                    via[table.name] = (fk.parent.name, parent, fk.column.name)
                    changed = True
                    break
    return [(t, owner.get(t.name) or via[t.name]) for t in reversed(Base.metadata.sorted_tables)
            if t.name in owner or t.name in via]


def _condition(table: Table, how, user_id: int):
    """The WHERE clause selecting the user's rows of `table`."""
    if isinstance(how, str):
        return table.c[how] == user_id
    fk_col, parent_name, parent_col = how
    parent = Base.metadata.tables[parent_name]
    parent_how = next(h for t, h in _owned_tables() if t.name == parent_name)
    return table.c[fk_col].in_(select(parent.c[parent_col]).where(_condition(parent, parent_how, user_id)))


def owned_table_names() -> list[str]:
    """The tables `delete_user_data` clears, children first (for tests and docs)."""
    return [t.name for t, _ in _owned_tables()]


def _delete_files(user_id: int) -> None:
    """The user's stored uploads: their folder under FILE_STORE_DIR (best effort; the rows are already gone)."""
    root = get_settings().path(get_settings().FILE_STORE_DIR).resolve()
    folder = (root / str(user_id)).resolve()
    if folder.parent == root and folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)


def delete_user_data(session: Session, user: User, *, keep_user: bool = True) -> dict[str, int]:
    """Delete every row the user owns (and their stored files, and the in-memory ranking state); with
    `keep_user=False` also the users row. Returns the rows deleted per table. One transaction."""
    user_id = user.id
    ranking.forget(user_id)  # first: a running job must not write matches while the rows go
    counts: dict[str, int] = {}
    try:
        for table, how in _owned_tables():
            counts[table.name] = session.execute(delete(table).where(_condition(table, how, user_id))).rowcount
        if not keep_user:
            counts[User.__tablename__] = session.execute(delete(User).where(User.id == user_id)).rowcount
        session.commit()
    except Exception:
        session.rollback()
        raise
    _delete_files(user_id)
    ranking.forget(user_id)  # a poll during the delete may have started a job
    return counts


def delete_account(session: Session, user: User) -> dict[str, int]:
    return delete_user_data(session, user, keep_user=False)


def audit(action: str, user_id: int, counts: dict[str, int]) -> None:
    """One audit line: the action, the user's id and how many rows went. No email, no name, no content."""
    log_event(f"account.{action}", user_id=user_id, rows_deleted=sum(counts.values()))
