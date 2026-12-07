"""Application settings, read from environment variables and `.env` (see docs/CONTRACTS.md §2)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
# The example secret in .env.example. Fine on a laptop; a deployed server refuses to start with it.
PLACEHOLDER_JWT_SECRET = "change-me-to-a-long-random-string-32-chars-min"
MIN_JWT_SECRET_CHARS = 32
DEV_ENVIRONMENTS = {"dev", "test"}  # APP_ENV values where the placeholder secret is accepted


class Settings(BaseSettings):
    """All configuration keys. Defaults run the whole app offline with fake providers."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    APP_ENV: str = "dev"
    DATABASE_URL: str = "sqlite:///./var/calibrada.db"
    JWT_SECRET: str = PLACEHOLDER_JWT_SECRET  # refused outside dev/test (check_secrets)
    JWT_EXPIRE_MINUTES: int = 60 * 12
    # "Continue as Ana / Ben (demo)". Off unless switched on: .env.example, the test suite and the demo set it to
    # true explicitly; a deployment that forgets the key gets no shared demo accounts.
    DEMO_LOGIN: bool = False
    GOOGLE_CLIENT_ID: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    ADMIN_EMAILS: str = ""  # comma-separated; empty = every signed-in user may use /v1/admin (dev only)
    # Developer view. On: the Lab page and its endpoints, the per-scorer numbers and the raw posting text are
    # served. Off (the default, and what users get): Lab endpoints answer 404 (except to ADMIN_EMAILS) and the
    # debug fields are left out of every API response. `python scripts/dev.py api` / `dev` turn it on.
    DEV_MODE: bool = False
    # Invite list for Google sign-in: comma-separated emails and/or "@domain" entries. Empty = any verified
    # Google account. Checked at sign-in and on every request, so removing someone takes effect at once.
    ALLOWED_EMAILS: str = ""
    # Email + password sign-in (/v1/auth/register and /v1/auth/login). Off by default: nobody verifies the email
    # address yet, so turn it on for class demos and trusted testers. ALLOWED_EMAILS applies here too, and turning
    # it off signs password accounts out on their next request. `python scripts/dev.py api` / `dev` turn it on.
    PASSWORD_LOGIN: bool = False
    LLM_RATE_LIMIT_PER_HOUR: int = 0  # AI requests per user per rolling hour (analyze, CV upload, assistant); 0 = off
    LLM_RATE_LIMIT_GLOBAL_PER_DAY: int = 0  # AI requests from everyone per rolling 24 h; 0 = off
    # AI re-rank (beta, opt-in per user with preferences.rank_mode = "ai"). Off = every feed uses the rules order,
    # whatever the users chose. A feed load that needs new judgments counts as one AI request for the limits above.
    LLM_RERANK_ENABLED: bool = False
    RERANK_TOP_N: int = 50  # the rules' top N shown jobs are judged and re-ordered; the rest keep the rules order
    RERANK_WORKERS: int = 6  # parallel judge calls on a real provider (the fake runs one at a time)
    # "visible" judges only shown jobs. "wide" (experimental, search4) also judges rule-"weak" jobs whose direction
    # fit (target title + level, ml/direction.py) is at least RERANK_WIDE_MIN_DIRECTION, up to RERANK_WIDE_CAP jobs in
    # all; such a job is shown only when the judge scores it RERANK_WIDE_MIN_SCORE or more. Gates still hide FAIL.
    RERANK_SCOPE: str = "visible"
    RERANK_WIDE_CAP: int = 150
    RERANK_WIDE_MIN_DIRECTION: float = 0.5  # the value measured in search4 (docs/EXPERIMENTS.md)
    RERANK_WIDE_MIN_SCORE: int = 60

    LLM_PROVIDER: str = "fake"
    LLM_MODEL: str = ""
    LLM_BASE_URL: str = ""
    LLM_API_KEY: str = ""
    LLM_FAKE_WITHOUT_KEY: bool = False  # openai_compat with an empty LLM_API_KEY falls back to the fake provider
    LLM_CLI_COMMAND: str = ""
    LLM_TIMEOUT_S: int = 60
    LLM_RETRY_TIMEOUT_S: int = 0  # ingest's in-run retry of timed-out extractions; 0 = same as LLM_TIMEOUT_S
    LLM_JSON_MODE: bool = True  # openai_compat: send response_format json_object (off for Anthropic's endpoint)
    LLM_SEND_TEMPERATURE: bool = True  # openai_compat: send temperature (off for models that reject it)
    LLM_NUM_CTX: int = 8192  # Ollama context; its own default (4096) silently cuts long postings
    LLM_THINK: str = "false"  # ollama: false | true | auto (auto = send nothing, the model's default; X12)
    LLM_CACHE_DIR: str = "./var/llm_cache"
    LLM_CACHE: str = "on"  # on | off; off = the response cache is neither read nor written (X19)
    LLM_FAKE_LATENCY_MS: int = 0  # fake provider sleeps this long per call (X19); >0 also lets it be cached
    JUDGE_PROVIDER: str = ""
    JUDGE_MODEL: str = ""
    PROMPT_PINS: str = ""  # e.g. "cv_extract=1,agent_system=1"; empty = latest version

    # Optional second pass of ai.redact (X23, docs/EXPERIMENTS.md): after the rules, a tiny local Ollama model
    # lists the names they missed. off | llm. It only ever removes names, and fails open (rules output kept).
    REDACT_SECOND_PASS: str = "off"
    REDACT_LLM_MODEL: str = "qwen2.5:0.5b"
    REDACT_LLM_BASE_URL: str = ""  # empty = http://localhost:11434
    REDACT_LLM_TIMEOUT_S: int = 30

    EMBED_PROVIDER: str = "fake"
    EMBED_MODEL: str = "BAAI/bge-small-en-v1.5"

    # Phase 1 ranks with the deterministic weighted formula. "auto" = "learned" if its artifact exists (Phase 2).
    ACTIVE_SCORER: str = "weighted"
    # X02: "remove" drops English stop words in the TF-IDF and BM25 scorers (and so in hybrid_rrf); "keep" = as before.
    LEXICAL_STOPWORDS: Literal["keep", "remove"] = "keep"
    # Matching suite answer key: empty = data/labels/labels_sample.csv (synthetic). Point it at the team's adjudicated
    # blind labels (one row per user + posting). MATCHING_SPLIT: all | dev | test, split by posting (no leakage).
    MATCHING_LABELS: str = ""
    MATCHING_SPLIT: str = "all"
    ML_ARTIFACT_DIR: str = "./ml/artifacts"
    RAG_MIN_SCORE: float | None = None  # None = per-embedder default (see ai/rag.py)

    SLACK_WEBHOOK_URL: str = ""
    INGEST_CRON: str = "0 8 * * *"
    SCHEDULER_ENABLED: bool = False
    INGEST_LIVE: bool = False  # fetch the public boards in ingest/sources.yaml; off = fixture only (tests, CI)
    LOCAL_POSTINGS_JSONL: str = ""  # your own postings file, outside the repo; set = the "local" source is on
    FILE_STORE_DIR: str = "./var/files"
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # pasted-job files (/v1/analyze/source)
    MAX_CV_UPLOAD_BYTES: int = 20 * 1024 * 1024  # CV upload and redact preview (design-heavy CVs with photos)
    MAX_UPLOAD_PAGES: int = 20
    EVAL_HISTORY_PATH: str = "./evals/history/runs.jsonl"
    # MLflow (pip install -r requirements-extras.txt): every eval/experiment command logs its runs there.
    MLFLOW_TRACKING_URI: str = ""  # empty = the local, git-ignored store sqlite:///mlruns/mlflow.db
    MLFLOW_DISABLE: bool = False  # true = never import or log to mlflow (the tests set it)
    # Logs (backend/app/observability.py, docs/OBSERVABILITY.md). stdout uses LOG_FORMAT; the file under LOG_DIR
    # is always JSON Lines (app.jsonl, rotated at 5 MB, 5 old files kept). Empty LOG_DIR = stdout only.
    LOG_LEVEL: str = "INFO"  # DEBUG | INFO | WARNING | ERROR
    LOG_FORMAT: Literal["text", "json"] = "text"
    LOG_DIR: str = "./var/logs"

    def path(self, value: str) -> Path:
        """Resolve a relative path setting against the repository root."""
        p = Path(value)
        return p if p.is_absolute() else (REPO_ROOT / p)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def email_allowed(self, email: str) -> bool:
        """True when ALLOWED_EMAILS is empty, lists this email, or lists its "@domain"."""
        entries = {e.strip().lower() for e in self.ALLOWED_EMAILS.split(",") if e.strip()}
        if not entries:
            return True
        email = email.strip().lower()
        return email in entries or ("@" + email.rpartition("@")[2]) in entries

    @property
    def resolved_database_url(self) -> str:
        """SQLite relative paths are resolved against the repo root so every command uses one file."""
        url = self.DATABASE_URL
        if url.startswith("sqlite:///./"):
            db_path = REPO_ROOT / url.removeprefix("sqlite:///./")
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path}"
        return url

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")


def check_secrets(s: Settings) -> None:
    """Refuse to start a deployed server whose JWT_SECRET is the example placeholder or shorter than
    MIN_JWT_SECRET_CHARS: anyone who knows it could sign their own tokens. APP_ENV dev and test (laptops,
    the test suite, CI) accept anything. The error names the key and the fix, never the value."""
    if s.APP_ENV.strip().lower() in DEV_ENVIRONMENTS:
        return
    secret = s.JWT_SECRET.strip()
    if secret.lower().startswith("change-me") or len(secret) < MIN_JWT_SECRET_CHARS:
        raise RuntimeError(
            f"JWT_SECRET is the example placeholder or shorter than {MIN_JWT_SECRET_CHARS} characters, and "
            f"APP_ENV={s.APP_ENV.strip() or '(empty)'} is not dev or test. Set a random secret, for example the "
            "output of `openssl rand -hex 32`, in the server's environment or .env, then start the API again.")


@lru_cache
def get_settings() -> Settings:
    """Cached settings. Tests call `get_settings.cache_clear()` after changing env vars."""
    return Settings()
