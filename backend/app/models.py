"""SQLAlchemy 2 models: every table in docs/CONTRACTS.md §3. Portable types only (JSON, not ARRAY)."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base, EmbeddingVector, UTCDateTime


def utcnow() -> datetime:
    return datetime.now(UTC)


TS = UTCDateTime()


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    auth_provider: Mapped[str] = mapped_column(String(20))  # google | password | demo | guest
    google_sub: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # scrypt hash (auth.hash_password) for auth_provider "password"; null for everyone else. Never sent out.
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Preferences(Base):
    __tablename__ = "preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    target_titles: Mapped[list] = mapped_column(JSON, default=list)
    locations: Mapped[list] = mapped_column(JSON, default=list)
    work_modes: Mapped[list] = mapped_column(JSON, default=list)
    min_salary_cad: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    hard_constraints: Mapped[list] = mapped_column(JSON, default=list)
    feed_cap: Mapped[int] = mapped_column(Integer, default=10)
    posted_within_days: Mapped[int] = mapped_column(Integer, default=30)
    # The onboarding's "what should rank first?" choice: skills | mix | direction (docs/PLAN.md, #39).
    # Stored now; the matcher does not read it yet. Null means the default, "mix".
    fit_focus: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # "strict" (default): a required degree above yours blocks; "aim_high": shown lower instead (EDUCATION_RULES M)
    degree_strictness: Mapped[str] = mapped_column(String(20), default="strict", server_default="strict")
    # "rules" (default): the feed is in the rules order. "ai": an LLM judge re-orders the top jobs (beta, opt-in,
    # and only when the server sets LLM_RERANK_ENABLED). Gates and labels never change (docs/CONTRACTS.md).
    rank_mode: Mapped[str] = mapped_column(String(10), default="rules", server_default="rules")
    # Relocation (migration 0008_relocation): open_to_relocate with an empty relocate_to = "anywhere in Canada";
    # relocate_to lists the places the user would move to ("Calgary, AB", "BC", "Canada"). See ml/gates.py.
    open_to_relocate: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    relocate_to: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # When the user finished or skipped the preferences onboarding; null = show it (migration 0005).
    onboarded_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    # When the user first saw the Radar's spotlight tour; null = show it once (migration 0007_tour_seen).
    tour_seen_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class SuggestedTitle(Base):
    """A role the user did not list but might fit (ml/roles.py taxonomy, optionally refined by the LLM).

    One row per (user, title): a dismissed title keeps its row so it is never suggested again. Accepted titles join
    the user's target titles for scoring and for the daily ingest queries (migration 0010_suggested_titles)."""

    __tablename__ = "suggested_titles"
    __table_args__ = (UniqueConstraint("user_id", "title_key", name="uq_suggested_titles_user_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    title_key: Mapped[str] = mapped_column(String(120))  # ml.roles.title_key(title): lower case, single spaces
    source: Mapped[str] = mapped_column(String(10))  # taxonomy | llm
    status: Mapped[str] = mapped_column(String(10), default="suggested")  # suggested | accepted | dismissed
    why: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class CVDocument(Base):
    __tablename__ = "cv_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    stored_path: Mapped[str] = mapped_column(String(500))
    text_chars: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Fact(Base):
    __tablename__ = "facts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # skill/education/experience/domain/language/authorization/licence
    value: Mapped[str] = mapped_column(String(300))
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-3
    years: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="cv")  # cv/user/application
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    # When the fact happened: a job's or a degree's start and end, a licence's issue date (start).
    # A null end with a start means "ongoing". A date on 1 January means "that year" (month unknown).
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (UniqueConstraint("source", "source_id", name="uq_postings_source_source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(10), default="public", index=True)  # public/private
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    source: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(300))
    location_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    province: Mapped[str | None] = mapped_column(String(10), nullable=True)
    country: Mapped[str | None] = mapped_column(String(10), nullable=True)
    work_mode: Mapped[str] = mapped_column(String(10), default="unknown")  # onsite/hybrid/remote/unknown
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    salary_unit: Mapped[str] = mapped_column(String(10), default="unknown")  # hour/year/unknown
    description: Mapped[str] = mapped_column(Text, default="")
    requirements: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    quality: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    first_seen: Mapped[datetime] = mapped_column(TS, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(TS, default=utcnow)
    misses: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)  # active/gone
    content_hash: Mapped[str] = mapped_column(String(64), index=True)


class PostingChunk(Base):
    __tablename__ = "posting_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(EmbeddingVector, nullable=True)
    # Which embedder made the vector. Vectors of different models/sizes are never compared (ai/embeddings.py);
    # "legacy" = written before these columns existed; `python scripts/dev.py reembed` rewrites them.
    embed_model: Mapped[str] = mapped_column(String(120), default="legacy", server_default="legacy")
    embed_dim: Mapped[int] = mapped_column(Integer, default=384, server_default="384")


class FactEmbedding(Base):
    __tablename__ = "fact_embeddings"
    fact_id: Mapped[int] = mapped_column(ForeignKey("facts.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    embedding: Mapped[list] = mapped_column(EmbeddingVector)
    embed_model: Mapped[str] = mapped_column(String(120), default="legacy", server_default="legacy")
    embed_dim: Mapped[int] = mapped_column(Integer, default=384, server_default="384")


class EmbeddingCacheEntry(Base):
    """One embedded text, keyed by the embedder that made it and the sha256 of the normalized text
    (ai/embedding_cache.py). Holds no text, only its hash and vector; 384-dim and 1024-dim rows never mix."""

    __tablename__ = "embedding_cache"
    embed_model: Mapped[str] = mapped_column(String(120), primary_key=True)
    embed_dim: Mapped[int] = mapped_column(Integer, primary_key=True)
    text_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    embedding: Mapped[list] = mapped_column(EmbeddingVector)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user_id", "posting_id", name="uq_matches_user_posting"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id", ondelete="CASCADE"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    scorer_version: Mapped[str] = mapped_column(String(50))
    profile_hash: Mapped[str] = mapped_column(String(64))
    computed_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class RerankCache(Base):
    """One AI re-rank judgment, so a feed reload costs nothing. A new profile summary, posting text, prompt
    version or model is a new key; old rows are simply not read again. Holds the judge's short reply only."""

    __tablename__ = "rerank_cache"
    __table_args__ = (UniqueConstraint("user_id", "profile_hash", "content_hash", "prompt_version", "model",
                                       name="uq_rerank_cache_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    profile_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the redacted profile summary the judge saw
    content_hash: Mapped[str] = mapped_column(String(64))  # postings.content_hash
    prompt_version: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)  # null = the judge failed: rules order
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    quote: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "posting_id", name="uq_applications_user_posting"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20))  # saved/applied/interview/offer/rejected/withdrawn
    notes: Mapped[str] = mapped_column(Text, default="")
    deadline: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)


class ApplicationEvent(Base):
    __tablename__ = "application_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20))  # match/agent_answer
    target_id: Mapped[int] = mapped_column(Integer)
    value: Mapped[int] = mapped_column(Integer)  # +1/-1
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[dict] = mapped_column(JSON, default=dict)
    prompt_version: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class LLMCall(Base):
    """Metadata only: never the prompt text, never CV content."""

    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(String(30), index=True)
    prompt_name: Mapped[str] = mapped_column(String(50))
    prompt_version: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class IngestRun(Base):
    __tablename__ = "ingest_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    status: Mapped[str] = mapped_column(String(10))  # running/ok/failed
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class EvalRunRow(Base):
    """Mirror of evals/history/runs.jsonl (see evals/contracts.py)."""

    __tablename__ = "eval_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    suite: Mapped[str] = mapped_column(String(30), index=True)
    variant: Mapped[str] = mapped_column(String(100))
    dataset: Mapped[str] = mapped_column(String(200))
    dataset_hash: Mapped[str] = mapped_column(String(64))
    git_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    n: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(JSON)
    notes: Mapped[str] = mapped_column(Text, default="")
