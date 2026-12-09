"""Persistent embedding cache: the `embedding_cache` table behind `ai.embeddings.embed_texts`.

Keyed by (embed_model, embed_dim, sha256 of the normalized text), so a bge-small 384-dim vector and a Titan 1024-dim
vector of the same text are two rows that never meet. `embed_cached(session, texts)` is the entry point for code
that has a database session (posting chunks, facts, assistant queries, the scoring warm-up). Rows hold no text.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.embeddings import CacheReport, embed_texts, get_embedder
from backend.app.config import get_settings
from backend.app.models import EmbeddingCacheEntry
from backend.app.observability import log_event

BATCH = 500  # keys per IN (...) lookup and rows per insert


def cache_enabled(embedder=None) -> bool:
    """EMBED_CACHE: on / off, or auto = on for every embedder except `fake` (cheaper to recompute than to read)."""
    mode = get_settings().EMBED_CACHE
    if mode != "auto":
        return mode == "on"
    return getattr(embedder or get_embedder(), "name", "") != "fake"


class DbVectorStore:
    """`VectorStore` on the caller's session: lookups and writes join its transaction (no second connection, so
    no lock fight on SQLite). Each runs in a savepoint: a database without the table (not migrated yet) degrades to
    "no cache" with a warning instead of aborting the caller's transaction."""

    def __init__(self, session: Session):
        self.session = session

    def get_many(self, model: str, dim: int, keys: list[str]) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {}
        try:
            with self.session.begin_nested():
                for i in range(0, len(keys), BATCH):
                    rows = self.session.execute(
                        select(EmbeddingCacheEntry.text_sha256, EmbeddingCacheEntry.embedding)
                        .where(EmbeddingCacheEntry.embed_model == model, EmbeddingCacheEntry.embed_dim == dim,
                               EmbeddingCacheEntry.text_sha256.in_(keys[i:i + BATCH])))
                    out.update({k: list(v) for k, v in rows})
        except Exception as e:  # noqa: BLE001 - a cache that cannot be read is a cache miss, never an error
            log_event("embed.cache_unavailable", level="warning", op="read", error_type=type(e).__name__)
            return {}
        return out

    def put_many(self, model: str, dim: int, vectors: dict[str, list[float]]) -> None:
        if not vectors:
            return
        dialect = self.session.get_bind().dialect.name
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        now = datetime.now(UTC)
        rows = [{"embed_model": model, "embed_dim": dim, "text_sha256": k, "embedding": v, "created_at": now}
                for k, v in vectors.items()]
        try:
            with self.session.begin_nested():
                for i in range(0, len(rows), BATCH):
                    # Two requests may embed the same text at once: the second insert is simply skipped.
                    self.session.execute(insert(EmbeddingCacheEntry).on_conflict_do_nothing(), rows[i:i + BATCH])
        except Exception as e:  # noqa: BLE001 - failing to cache must not fail the feature
            log_event("embed.cache_unavailable", level="warning", op="write", error_type=type(e).__name__)


def _log(model: str, dim: int):
    def report(rep: CacheReport) -> None:
        level = "info" if rep.misses or rep.requested > 1 else "debug"
        log_event("embed.cache", level=level, duration_ms=rep.seconds * 1000, embed_model=model, embed_dim=dim,
                  requested=rep.requested, unique=rep.unique, memo_hits=rep.memo_hits, db_hits=rep.store_hits,
                  misses=rep.misses, stored=rep.stored)
    return report


def embed_cached(session: Session, texts: list[str], embedder=None) -> list[list[float]]:
    """Vectors for `texts` through memo -> embedding_cache table -> embedder (misses only, one batch) -> write back.
    `embedder` defaults to the configured one. Logs one `embed.cache` event with the hit/miss counts."""
    e = embedder or get_embedder()
    store = DbVectorStore(session) if cache_enabled(e) else None
    return embed_texts(texts, embedder=e, store=store, report=_log(e.model, e.dim))
