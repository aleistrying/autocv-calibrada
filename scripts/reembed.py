"""Rebuild every stored vector with the embedder configured now (EMBED_PROVIDER), then rescore every user.

    python scripts/dev.py reembed              with the .env embedder (fake by default)
    python scripts/dev.py reembed --real-ai    with fastembed, the embedder `api --real-ai` uses

Vectors from two embedders are not comparable: a database seeded with the fake embedder and an API started with
fastembed would compare a fastembed query with fake posting chunks. Run this once after switching, either way.
Touches posting chunks, confirmed-fact vectors and cached matches; facts, labels and gates stay as they are.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from ai.rag import index_posting  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.db import session_scope  # noqa: E402
from backend.app.models import Fact, Posting, User  # noqa: E402
from backend.app.services.jobs import rescore_user  # noqa: E402
from backend.app.services.profile import embed_fact  # noqa: E402


def main() -> None:
    s = get_settings()
    start = time.perf_counter()
    print(f"re-embedding with {s.EMBED_PROVIDER} ({s.EMBED_MODEL if s.EMBED_PROVIDER != 'fake' else 'hash'}) ...",
          flush=True)
    with session_scope() as session:
        postings = session.scalars(select(Posting)).all()
        chunks = sum(index_posting(session, p) for p in postings)
        facts = session.scalars(select(Fact).where(Fact.confirmed.is_(True))).all()
        for f in facts:
            embed_fact(session, f)
        session.flush()
        users = session.scalars(select(User)).all()
        for u in users:
            rescore_user(session, u, force=True)
    print(f"done in {time.perf_counter() - start:.0f} s: {len(postings)} postings ({chunks} chunks), "
          f"{len(facts)} confirmed facts, {len(users)} users rescored")


if __name__ == "__main__":
    main()
