"""Pydantic v2 request/response schemas for the HTTP API (docs/CONTRACTS.md §5). Owner: Carlos."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from backend.app.config import get_settings
from ingest.contracts import Requirements
from ml.contracts import Explanation, MatchResult, ScorerOutput

FitFocus = Literal["skills", "mix", "direction"]
FactKind = Literal["skill", "education", "experience", "domain", "language", "authorization", "licence"]
WorkMode = Literal["onsite", "hybrid", "remote", "unknown"]
AppStatus = Literal["saved", "applied", "interview", "offer", "rejected", "withdrawn"]
MAX_EVIDENCE_QUOTE_CHARS = 2000


def _not_blank(value: str | None) -> str | None:
    """A text field of only spaces is refused (422) like an empty one; surrounding spaces are trimmed."""
    if value is None:
        return None
    if not value.strip():
        raise ValueError("must not be blank")
    return value.strip()


def _drop_blank(values: list[str]) -> list[str]:
    """List entries that are only spaces are dropped; the others are trimmed."""
    return [v.strip() for v in values if v.strip()]


NonBlank = Annotated[str, AfterValidator(_not_blank)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- health & auth ----------
class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db: str
    embedder: str
    llm_provider: str
    llm_model: str
    scheduler: str
    active_scorer: str
    redaction: str = "rules"


class AIInfoOut(BaseModel):
    """The model in use, for the app's "AI: ..." line. `sends_out`: the cleaned text leaves this server for it."""

    provider: str  # fake | openai_compat | ollama | cli
    model: str
    label: str  # "Claude Haiku", "offline demo", "qwen3:4b (local)"
    sends_out: bool


class AuthConfigOut(BaseModel):
    google_client_id: str
    demo_login: bool
    dev_mode: bool = False  # DEV_MODE: the frontend shows the Lab and the developer panels only when true
    rerank_enabled: bool = False  # LLM_RERANK_ENABLED: the Profile's "Order my matches" toggle can pick AI
    password_login: bool = False  # PASSWORD_LOGIN: the login page's email + password form works
    ai: AIInfoOut | None = None  # which model reads CVs and answers questions (ai.llm.describe_ai)


class GoogleLoginIn(BaseModel):
    id_token: str = Field(min_length=10)


class DemoLoginIn(BaseModel):
    user: Literal["ana", "ben", "new"]  # "new" = a fresh synthetic account with no CV (services/demo_data.py)


# Shape check only (something@something.tld); nobody verifies that the address is real yet.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class PasswordRegisterIn(BaseModel):
    email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(default="", max_length=200)


class PasswordLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORM):
    id: int
    email: str
    display_name: str
    auth_provider: str
    is_demo: bool
    # auth.is_admin, computed per request (not a column): the web app shows the Lab and Monitoring tabs only then.
    is_admin: bool = False


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


# ---------- profile ----------
class PreferencesIn(BaseModel):
    # At most 20 titles of 120 characters (QA review 2026-12-07: there was no limit); blank entries are dropped.
    target_titles: Annotated[list[Annotated[str, Field(max_length=120)]], AfterValidator(_drop_blank)] = Field(
        default=[], max_length=20)
    locations: list[str] = []
    work_modes: list[WorkMode] = []
    min_salary_cad: int | None = Field(default=None, ge=0)
    education_level: Literal["none", "diploma", "bachelor", "master", "phd"] | None = None
    hard_constraints: list[str] = []
    feed_cap: int = Field(default=10, ge=1, le=50)
    posted_within_days: int = Field(default=30, ge=1, le=365)
    # The onboarding's "what should rank first?" choice. None (or left out) keeps the saved value.
    fit_focus: FitFocus | None = None
    degree_strictness: Literal["strict", "aim_high"] = "strict"
    # "rules" (default) or "ai" (beta re-rank). Changes only when sent, like degree_strictness.
    rank_mode: Literal["rules", "ai"] = "rules"
    # Relocation: True with relocate_to empty = "anywhere in Canada" (shown lower); relocate_to = "only to" these
    # places ("Calgary, AB", "AB" or "Alberta", "Canada"). Both change only when sent, like degree_strictness.
    open_to_relocate: bool = False
    # Entries of only spaces are dropped (they matched no place and showed as an empty chip).
    relocate_to: Annotated[list[Annotated[str, Field(min_length=1, max_length=80)]], AfterValidator(_drop_blank)] = (
        Field(default=[], max_length=20))


class PreferencesOut(PreferencesIn, ORM):
    # Rows saved before the input limits existed are still served as they are (the limits apply to input).
    target_titles: list[str] = []
    relocate_to: list[str] = []
    updated_at: datetime | None = None
    onboarded_at: datetime | None = None  # set by POST /v1/preferences/onboarded; null = show the onboarding
    tour_seen_at: datetime | None = None  # set by POST /v1/preferences/tour-seen; null = show the tour once


class FactCreate(BaseModel):
    kind: FactKind
    value: NonBlank = Field(min_length=1, max_length=300)  # "   " is 422
    level: int | None = Field(default=None, ge=0, le=3)
    years: float | None = Field(default=None, ge=0, le=60)
    evidence_quote: str | None = Field(default=None, max_length=MAX_EVIDENCE_QUOTE_CHARS)
    valid_until: date | None = None
    start_date: date | None = None  # filled from the evidence quote when left out (services/fact_dates.py)
    end_date: date | None = None


class FactPatch(BaseModel):
    kind: FactKind | None = None
    value: NonBlank | None = Field(default=None, min_length=1, max_length=300)
    level: int | None = Field(default=None, ge=0, le=3)
    years: float | None = Field(default=None, ge=0, le=60)
    evidence_quote: str | None = Field(default=None, max_length=MAX_EVIDENCE_QUOTE_CHARS)
    confirmed: bool | None = None
    valid_until: date | None = None
    start_date: date | None = None
    end_date: date | None = None


class FactOut(ORM):
    id: int
    kind: str
    value: str
    level: int | None
    years: float | None
    evidence_quote: str | None
    source: str
    confirmed: bool
    valid_until: date | None
    start_date: date | None = None
    end_date: date | None = None
    created_at: datetime
    # How many of the user's scored jobs ask for this fact; one input of the sort rule (services/fact_order.py).
    match_uses: int = 0


class CVDocumentOut(ORM):
    id: int
    filename: str
    mime: str
    size_bytes: int
    text_chars: int
    uploaded_at: datetime


class ProfileOut(BaseModel):
    user: UserOut
    preferences: PreferencesOut
    facts: list[FactOut]
    cv_documents: list[CVDocumentOut]


class ProfilePut(BaseModel):
    preferences: PreferencesIn | None = None
    new_facts: list[FactCreate] = []  # facts the user types by hand (source=user, confirmed)


class SuggestOption(BaseModel):
    value: str
    why: str  # one plain line: where the suggestion came from


class ListSuggestion(BaseModel):
    value: list[str]  # what the wizard preselects
    why: str
    options: list[SuggestOption] = []  # chips the user can tap, preselected ones included


class IntSuggestion(BaseModel):
    value: int | None
    why: str
    options: list[int] = []


class FocusSuggestion(BaseModel):
    value: FitFocus
    why: str


class PreferencesSuggestOut(BaseModel):
    """GET /v1/preferences/suggest: a prefilled answer, and a one-line why, for each onboarding step."""

    target_titles: ListSuggestion
    fit_focus: FocusSuggestion
    locations: ListSuggestion
    work_modes: ListSuggestion
    hard_constraints: ListSuggestion
    min_salary_cad: IntSuggestion
    feed_cap: IntSuggestion


class CVUploadOut(BaseModel):
    document: CVDocumentOut
    facts: list[FactOut]  # new, unconfirmed
    redactions: dict[str, int]  # how many names/emails/phones/links/... were removed before the LLM (ai/redact.py)


class RedactSegment(BaseModel):
    text: str
    tag: str | None = None  # None = kept as is; else the kind removed: name, email, phone, url, address, ...


class RedactPreviewOut(BaseModel):
    """What the AI would see of a CV: the redacted text and how many items of each kind were removed."""

    text: str
    counts: dict[str, int]  # email, url, phone, address, postal_code, name, dob, id_number, handle
    # The original text in pieces, each removed piece with its kind (ai.redact.redaction_segments), so the app can
    # show what was cleaned where. None when the two texts could not be lined up. The user's own CV, never logged.
    segments: list[RedactSegment] | None = None


# ---------- jobs ----------
class PostingOut(ORM):
    id: int
    scope: str
    source: str
    url: str | None
    title: str
    company: str
    location_text: str | None
    city: str | None
    province: str | None
    work_mode: str
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_unit: str
    published_at: datetime | None
    deadline: datetime | None
    status: str
    last_seen: datetime


# ---------- dev mode: what only developers get ----------
# Scoring internals a user cannot act on: the raw fit number, the per-scorer table and the contribution lines.
# They stay in the match cache and in the agent's tools; only the HTTP response leaves them out.
MATCH_DEBUG_FIELDS = ("fit", "active_scorer", "scorers", "coverage", "explanations", "scorer_version")


def _users_view(_value: object) -> bool:
    """exclude_if hook: True (= leave the field out of the JSON) unless DEV_MODE is on. Read per response."""
    return not get_settings().DEV_MODE


def _dev_only(default=None):
    return Field(default=default, exclude_if=_users_view)


class MatchOut(MatchResult):
    """A MatchResult as the API sends it. Without DEV_MODE the MATCH_DEBUG_FIELDS are left out of the JSON
    (not just hidden in the UI), so a user's browser never receives them. They are optional here so the
    OpenAPI schema says they may be absent. from_attributes lets the services pass a plain MatchResult."""

    model_config = ConfigDict(from_attributes=True)
    fit: float | None = _dev_only()
    active_scorer: str | None = _dev_only()
    scorers: list[ScorerOutput] | None = _dev_only()
    coverage: float | None = _dev_only()
    explanations: list[Explanation] | None = _dev_only()
    scorer_version: str | None = _dev_only()


class PostingDetailOut(PostingOut):
    """`description` (the raw posting text) is sent only with DEV_MODE; users follow `url` to the employer."""

    description: str | None = _dev_only()
    requirements: Requirements | None


class AiRerankOut(BaseModel):
    """The AI judge's view of one feed job (rank_mode "ai"). It only orders the feed: labels and gates are the
    rules'. `quote` is copied from the posting (checked as a substring); the UI marks the line as AI."""

    score: int  # 0..100
    reason: str
    quote: str


class MatchedViaOut(BaseModel):
    """Why a job is in this user's feed when it is not one of their own titles (additive)."""

    kind: Literal["suggested_role"] = "suggested_role"
    title: str  # the accepted suggested role the posting's title matches


class FeedItem(BaseModel):
    posting: PostingOut
    match: MatchOut
    application_status: AppStatus | None = None
    ai_rerank: AiRerankOut | None = None  # set only for jobs the AI judge ordered (additive)
    matched_via: MatchedViaOut | None = None  # set when only an accepted suggested role matches the title


class SuggestedTitleOut(BaseModel):
    """One "Roles you might also fit" chip."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    source: Literal["taxonomy", "llm"]
    status: Literal["suggested", "accepted", "dismissed"]
    why: str


class SuggestedTitlesOut(BaseModel):
    items: list[SuggestedTitleOut]  # open suggestions first, then accepted; dismissed ones are not listed
    llm_available: bool  # ROLE_SUGGEST_LLM: the "Ask AI" refresh may call the model


class FeedOut(BaseModel):
    items: list[FeedItem]
    checked_count: int  # active postings considered (after filters, before gates/fit)
    last_checked_at: datetime | None
    hidden_blocked: int  # FAIL gates (shown only with include_blocked=true)
    hidden_weak: int  # weak fit, never used to pad the feed
    active_scorer: str
    rank_mode: Literal["rules", "ai"] = "rules"  # the order actually used (AI needs the user's choice + the server)
    rank_note: str | None = None  # why AI order was not used, or only partly (switch off, limit reached)


class RankingStatusOut(BaseModel):
    """Deliberately no counts, totals or percentages: the user must not learn how many postings we hold."""
    state: Literal["idle", "ranking", "ready"]
    top_picks_ready: bool
    stage: Literal["sorting", "some", "enough", "many", "done"]


class JobDetailOut(BaseModel):
    posting: PostingDetailOut
    match: MatchOut | None
    application: "ApplicationOut | None" = None


class AnalyzeIn(BaseModel):
    text: str = Field(min_length=50, max_length=20_000)
    title: str | None = Field(default=None, max_length=300)
    company: str | None = Field(default=None, max_length=300)


class AnalyzeOut(BaseModel):
    posting: PostingDetailOut
    match: MatchOut


class AnalyzeSourceOut(AnalyzeOut):
    """POST /v1/analyze/source: the same private result plus how the input was read (additive)."""

    source_kind: str  # text | markdown | url | pdf | docx | txt | md | html
    truncated: bool = False  # the document was longer than 20,000 characters and was cut
    chars: int  # characters of posting text that were scored


class AnalyzeLabelsIn(BaseModel):
    """PATCH /v1/analyze/{posting_id}: fix the title/company the intake guessed. Omit a field to keep it."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    company: str | None = Field(default=None, min_length=1, max_length=300)


class SkillGapItem(BaseModel):
    skill: str
    job_count: int
    required_count: int
    nice_count: int
    posting_ids: list[int]


class SkillGapsOut(BaseModel):
    items: list[SkillGapItem]
    posting_ids: list[int]


# ---------- applications ----------
class ApplicationCreate(BaseModel):
    posting_id: int
    status: AppStatus = "saved"
    notes: str = Field(default="", max_length=5000)
    deadline: datetime | None = None


class ApplicationPatch(BaseModel):
    status: AppStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)
    deadline: datetime | None = None


class ApplicationEventOut(ORM):
    from_status: str | None
    to_status: str
    at: datetime


class ApplicationOut(ORM):
    id: int
    posting_id: int
    status: AppStatus
    notes: str
    deadline: datetime | None
    created_at: datetime
    updated_at: datetime
    posting: PostingOut
    events: list[ApplicationEventOut] = []


# ---------- agent & feedback ----------
class AgentAskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class AgentApproveIn(BaseModel):
    run_id: int


class AgentApproveOut(BaseModel):
    ok: bool
    message: str
    application: ApplicationOut


class FeedbackIn(BaseModel):
    target_type: Literal["match", "agent_answer"]
    target_id: int
    value: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=2000)


class FeedbackOut(BaseModel):
    id: int


# ---------- admin & evals ----------
class IngestRunOut(ORM):
    id: int
    source: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    counts: dict
    error: str | None


class DigestSendOut(BaseModel):
    sent: bool  # False when Slack is not configured or refused the message
    jobs: int
    preview: str  # the plain-text digest that was sent (never the webhook)


class IngestStartOut(BaseModel):
    run_id: int  # first run; one run per enabled source
    run_ids: list[int]


class LLMStatsRow(BaseModel):
    purpose: str
    prompt_name: str
    prompt_version: str
    provider: str
    model: str
    calls: int
    errors: int
    cache_hits: int
    p50_ms: float
    p95_ms: float
    input_tokens: int
    output_tokens: int


class LLMStatsOut(BaseModel):
    total_calls: int
    error_rate: float
    cache_hit_rate: float
    p50_ms: float
    p95_ms: float
    rows: list[LLMStatsRow]


class EvalRunOut(ORM):
    id: int
    run_id: str
    suite: str
    variant: str
    dataset: str
    dataset_hash: str
    git_sha: str | None
    created_at: datetime
    n: int
    metrics: dict[str, float]
    notes: str


# ---------- admin monitoring: GET /v1/admin/metrics (services/monitoring.py says how each one is measured) ----------

class CountItem(BaseModel):
    name: str
    count: int


class DayCount(BaseModel):
    day: date
    count: int
    errors: int = 0


class RouteGroupStats(BaseModel):
    group: str  # first path segment after /v1: jobs, profile, auth... ("health" for /health)
    requests: int
    errors_4xx: int
    errors_5xx: int
    p50_ms: float
    p95_ms: float


class MinutePoint(BaseModel):
    minute: datetime  # start of the minute, UTC
    requests: int
    errors: int  # status >= 400


class ServiceMetrics(BaseModel):
    window_s: int  # requests, rates and latency cover the last window_s seconds (or the uptime, if shorter)
    started_at: datetime
    uptime_s: float
    requests: int
    requests_per_min: float
    error_rate_4xx: float
    error_rate_5xx: float
    p50_ms: float
    p95_ms: float
    routes: list[RouteGroupStats]
    per_minute: list[MinutePoint]
    health: Literal["ok", "degraded"]
    db: str  # sqlite | postgresql | "error: <type>"
    db_ms: float  # one SELECT 1, timed now
    scheduler: Literal["running", "disabled", "stopped"]
    scheduler_next_run: datetime | None
    ingest_cron: str


class LLMUsageRow(BaseModel):
    provider: str
    model: str
    prompt_name: str
    prompt_version: str
    calls: int
    errors: int
    cache_hits: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    p95_ms: float


class AIMetrics(BaseModel):
    window_days: int
    calls: int
    provider_calls: int  # calls that reached the model (cache hits excluded)
    cache_hit_rate: float
    failures: int
    timeouts: int
    retries: int  # invalid-JSON replies; complete_json asks once more after each
    input_tokens: int
    output_tokens: int
    cost_usd: float
    priced: bool  # False when no call in the window was to a model with a known price
    rows: list[LLMUsageRow]
    per_day: list[DayCount]
    embed_provider: str
    embed_batches: int  # since restart
    embed_texts: int  # since restart: texts asked for
    embed_computed: int  # since restart: texts the embedder actually ran on (cache misses)
    embed_cache_rows: int  # vectors stored in the embedding_cache table
    kill_switch: bool


class GuardrailMetrics(BaseModel):
    hits: list[CountItem]  # since restart, by limit that refused the request
    rejected_uploads: list[CountItem]  # since restart, by error code
    signups_used: int  # guest + password accounts that exist now
    signups_cap: int  # GUEST_SIGNUP_MAX_TOTAL; 0 = no cap


class SourceCount(BaseModel):
    source: str
    total: int
    active: int


class IngestRunSummary(BaseModel):
    id: int
    source: str
    status: str
    started_at: datetime
    duration_s: float | None
    fetched: int
    new: int
    errors: int
    error: str | None


class JobsMetrics(BaseModel):
    total: int
    active: int
    gone: int
    new_per_day: list[DayCount]
    sources: list[SourceCount]
    runs: list[IngestRunSummary]
    with_requirements_rate: float  # of active postings
    with_must_have_rate: float  # of active postings
    no_skill_fit_cap: float  # ml.score.NO_SKILL_EVIDENCE_FIT_CAP: what a posting with no must-have is capped at


class UserMatchStats(BaseModel):
    user: str  # "user #<id>" or "all users": never a name or an email
    kind: str  # demo | guest | password | google | all
    matches: int  # stored matches for active postings
    strong: int
    possible: int
    weak: int
    blocked: int
    unknown: int  # not blocked, but at least one gate UNKNOWN
    saved: int
    applied: int


class EvalMetric(BaseModel):
    suite: str
    variant: str
    metric: str
    value: float
    n: int
    created_at: datetime


class MatchingMetrics(BaseModel):
    overall: UserMatchStats
    users: list[UserMatchStats]
    evals: list[EvalMetric]
    strong_threshold: float
    possible_threshold: float


class MetricsOut(BaseModel):
    generated_at: datetime
    db_measured_at: datetime  # the database sections are cached for a few seconds (monitoring.DB_CACHE_S)
    service: ServiceMetrics
    ai: AIMetrics
    guardrails: GuardrailMetrics
    jobs: JobsMetrics
    matching: MatchingMetrics


JobDetailOut.model_rebuild()

