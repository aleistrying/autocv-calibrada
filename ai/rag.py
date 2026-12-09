"""Chunking, embedding and scoped vector search over posting chunks.

Scope filtering (public, or private AND owned by the user; active only) happens IN THE QUERY,
before any ranking. On PostgreSQL ranking is pgvector cosine distance; on SQLite it is numpy.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel
from sqlalchemy import Float, cast, delete, literal, or_, select
from sqlalchemy.orm import Session

from ai.embedding_cache import embed_cached
from ai.embeddings import EmbeddingMismatch, embed_key, get_embedder
from backend.app.config import get_settings
from backend.app.db import is_postgres
from backend.app.models import Posting, PostingChunk

# cosine below this = "not found" (calibrated per model; bedrock_titan: see docs/EXPERIMENTS.md, Bedrock section)
DEFAULT_MIN_SCORE = {"fake": 0.15, "fastembed": 0.6, "bedrock_titan": 0.15}
CHUNK_CHARS = 700
CHUNK_OVERLAP = 120


class RagAnswer(BaseModel):
    answer: str = ""
    used_ids: list[int] = []
    no_match: bool = False


@dataclass
class Hit:
    chunk_id: int
    posting_id: int
    title: str
    company: str
    text: str
    score: float


def min_score() -> float:
    s = get_settings()
    return s.RAG_MIN_SCORE if s.RAG_MIN_SCORE is not None else DEFAULT_MIN_SCORE.get(s.EMBED_PROVIDER, 0.5)


def chunk_text(text_: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Paragraph-aware fixed-size chunks with overlap."""
    text_ = text_.strip()
    if len(text_) <= size:
        return [text_] if text_ else []
    chunks, start = [], 0
    while start < len(text_):
        end = min(len(text_), start + size)
        if end < len(text_):
            cut = text_.rfind("\n", start + size // 2, end)
            end = cut if cut > start else end
        chunks.append(text_[start:end].strip())
        if end >= len(text_):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]


def index_posting(session: Session, posting: Posting) -> int:
    """(Re)build the chunks + embeddings of one posting. Title is prefixed so chunks carry context."""
    session.execute(delete(PostingChunk).where(PostingChunk.posting_id == posting.id))
    chunks = chunk_text(posting.description)
    if not chunks:
        return 0
    embedder = get_embedder()
    vectors = embed_cached(session, [f"{posting.title}. {c}" for c in chunks], embedder)
    model, dim = embed_key(embedder)
    for i, (c, v) in enumerate(zip(chunks, vectors, strict=True)):
        session.add(PostingChunk(posting_id=posting.id, idx=i, text=c, embedding=v, embed_model=model,
                                 embed_dim=dim))
    session.flush()
    return len(chunks)


def visible_clause(user_id: int, active_only: bool = True) -> tuple:
    """The tenant rule as WHERE clauses: public, or private AND owned by `user_id`; plus active unless
    `active_only=False`. The one place this rule is written (the feed, Check a job and RAG all use it)."""
    clauses = (or_(Posting.scope == "public", (Posting.scope == "private") & (Posting.owner_user_id == user_id)),)
    return clauses + (Posting.status == "active",) if active_only else clauses


def vector_search(session: Session, user_id: int, query: str, k: int = 5) -> list[Hit]:
    """Top-k chunks visible to `user_id`, best chunk per posting, highest cosine first."""
    embedder = get_embedder()
    qvec = embed_cached(session, [query], embedder)[0]
    model, dim = embed_key(embedder)
    same_space = (PostingChunk.embed_model == model) & (PostingChunk.embed_dim == dim)
    if not session.scalar(select(PostingChunk.id).where(same_space).limit(1)):
        other = session.execute(select(PostingChunk.embed_model, PostingChunk.embed_dim).limit(1)).first()
        if other:  # chunks exist, but from another embedder: refuse rather than compare unlike vectors
            raise EmbeddingMismatch(f"the stored posting vectors come from {other[0]} ({other[1]} dims) but the "
                                    f"active embedder is {model} ({dim} dims). Run `python scripts/dev.py reembed`.")
    if is_postgres(session):
        from pgvector.sqlalchemy import Vector

        query_vec = cast(literal("[" + ",".join(f"{x:.7f}" for x in qvec) + "]"), Vector(dim))
        dist = PostingChunk.embedding.op("<=>", return_type=Float)(query_vec)  # pgvector cosine distance
        stmt = (select(PostingChunk.id, PostingChunk.posting_id, Posting.title, Posting.company, PostingChunk.text,
                       (1 - dist).label("score"))
                .join(Posting, Posting.id == PostingChunk.posting_id)
                .where(*visible_clause(user_id), same_space).order_by(dist).limit(k * 4))
        rows = [Hit(r[0], r[1], r[2], r[3], r[4], float(r[5])) for r in session.execute(stmt)]
    else:
        stmt = (select(PostingChunk.id, PostingChunk.posting_id, Posting.title, Posting.company, PostingChunk.text,
                       PostingChunk.embedding)
                .join(Posting, Posting.id == PostingChunk.posting_id).where(*visible_clause(user_id), same_space))
        data = session.execute(stmt).all()
        if not data:
            return []
        mat = np.array([r[5] for r in data], dtype=np.float32)
        scores = mat @ np.array(qvec, dtype=np.float32)
        order = np.argsort(-scores)[: k * 4]
        rows = [Hit(data[i][0], data[i][1], data[i][2], data[i][3], data[i][4], float(scores[i])) for i in order]
    best: dict[int, Hit] = {}
    for h in rows:
        if h.posting_id not in best:
            best[h.posting_id] = h
    return sorted(best.values(), key=lambda h: -h.score)[:k]


def best_sentence(chunk: str, query: str) -> str:
    """The sentence of a chunk sharing most words with the query (used as the cited quote)."""
    words = {w for w in query.lower().split() if len(w) > 3}
    sentences = [s.strip(" -") for s in chunk.replace("\n", ". ").split(". ") if s.strip(" -")]
    if not sentences:
        return chunk[:200]
    return max(sentences, key=lambda s: sum(w in s.lower() for w in words))[:240]


def answer(session: Session, user_id: int, question: str, k: int = 5) -> tuple[RagAnswer, list[Hit]]:
    """Retrieve, then answer with the rag_answer prompt. Below RAG_MIN_SCORE -> no match without an LLM call."""
    from ai.llm import complete_json

    hits = [h for h in vector_search(session, user_id, question, k) if h.score >= min_score()]
    if not hits:
        return RagAnswer(no_match=True), []
    chunks = "\n".join(f'<posting id="{h.posting_id}" title="{h.title.replace(chr(34), "")}">{h.text}</posting>'
                       for h in hits)
    result = complete_json("rag_answer", {"chunks": chunks, "question": question}, RagAnswer, purpose="rag",
                           session=session)
    return result, hits


