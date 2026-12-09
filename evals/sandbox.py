"""A throwaway SQLite database seeded from fixtures, so DB-backed suites never touch your dev data."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app import models  # noqa: F401 - registers tables
from backend.app.db import Base
from backend.app.models import Posting, User


@contextmanager
def seeded_session() -> Iterator[Session]:
    """Yield a session on a temp SQLite DB seeded by demo_data.seed; deleted on exit. No network, no LLM."""
    from backend.app.services.demo_data import seed

    with tempfile.TemporaryDirectory() as tmp:
        engine = create_engine(f"sqlite:///{Path(tmp) / 'eval.db'}")
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine, expire_on_commit=False)()
        try:
            seed(session)
            yield session
        finally:
            session.close()
            engine.dispose()


def user_by_key(session: Session, key: str) -> User:
    return session.scalar(select(User).where(User.email == f"{key}.demo@example.com"))


def posting_ids_by_source_id(session: Session) -> dict[str, int]:
    return {sid: pid for sid, pid in session.execute(select(Posting.source_id, Posting.id))}
