"""Application settings, read from environment variables and `.env` (see docs/CONTRACTS.md §2)."""

import logging
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
# The example secret in .env.example. Fine on a laptop; a deployed server refuses to start with it.
PLACEHOLDER_JWT_SECRET = "change-me-to-a-long-random-string-32-chars-min"
MIN_JWT_SECRET_CHARS = 32
DEV_ENVIRONMENTS = {"dev", "test"}  # APP_ENV values where the placeholder secret is accepted


def _email_set(csv: str) -> set[str]:
    """A comma-separated list of emails (or "@domain" entries) as a lower-case set; blanks are dropped."""
    return {e.strip().lower() for e in csv.split(",") if e.strip()}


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
    # POST /demo/reset puts Ana and Ben back to their seeded state (the deck's auto demo steps back with it).
    # Only for a demo server; needs DEMO_LOGIN too.
    DEMO_RESET: bool = False
    GOOGLE_CLIENT_ID: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    # Comma-separated. The owner's own email goes here on every environment: an account with a listed email is an
    # admin as soon as it signs up or signs in (checked on every request, nothing stored, so a copied database needs
    # no fix-up). Empty = every signed-in user may use /v1/admin, but only with DEV_MODE (local dev).
    ADMIN_EMAILS: str = ""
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
    # ---- Public-demo guardrails (backend/app/guardrails.py, ratelimit.py). All off/0 by default so local runs and
    # tests are unchanged; infra/deploy/demo.env.example holds the values the demo day uses. Counters live in this
    # process's memory (a restart resets them). Behind one venue Wi-Fi many people share one address: keep the
    # per-address numbers generous.
    RATE_LIMIT_IP_PER_MIN: int = 0  # requests per client address per minute, every route but /health; 0 = off
    RATE_LIMIT_USER_PER_MIN: int = 0  # requests per signed-in user per minute; 0 = off
    LLM_RATE_LIMIT_IP_PER_HOUR: int = 0  # AI requests per client address per hour, however many accounts; 0 = off
    # Lifetime-of-the-demo quotas per user for the paid routes (rolling 24 h window); 0 = off.
    USER_QUOTA_ANALYZE: int = 0  # Check a job (pasted, link or file)
    USER_QUOTA_AGENT: int = 0  # assistant questions
    USER_QUOTA_UPLOAD: int = 0  # CV uploads and "See what the AI sees" previews
    # true = every AI route answers 503 ai_paused (the feed falls back to the rules order). Flip it in .env and
    # restart if the Bedrock bill looks wrong; nothing else changes.
    LLM_KILL_SWITCH: bool = False
    GUEST_SIGNUP_MAX_PER_IP: int = 0  # new guest or password accounts per client address per 24 h; 0 = off
    GUEST_SIGNUP_MAX_TOTAL: int = 0  # guest + password accounts that exist at once; 0 = off
    MAX_REQUEST_BYTES: int = 0  # refuse a request whose Content-Length is larger, before reading it; 0 = off
    # Ana and Ben are shared by everyone who clicks "Continue as Ana": true = their data can't be written
    # (an account listed in ADMIN_EMAILS may). A persona may still ask the assistant and preview a CV.
    DEMO_PERSONA_READONLY: bool = False
    # true = nobody but ADMIN_EMAILS writes, except a user's own CV upload, checked jobs, assistant questions and
    # preferences (no tracking jobs, no fact edits, no feedback, no approvals).
    DEMO_READONLY: bool = False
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
    # LLM_PROVIDER=bedrock: Amazon Bedrock Converse. LLM_MODEL is a model or inference-profile id; credentials come
    # from the standard AWS chain (AWS_PROFILE locally, the instance role on EC2), never from .env.
    BEDROCK_REGION: str = "ca-central-1"
    BEDROCK_MAX_TOKENS: int = 8192  # high on purpose: reasoning models spend output tokens on thinking first
    BEDROCK_MAX_RETRIES: int = 5  # ThrottlingException / 5xx retries with exponential backoff
    BEDROCK_SEND_TEMPERATURE: bool = True  # off for models that reject the field; Ergo is switched off automatically
    BEDROCK_PRICE_IN_PER_M: float = 0.0  # USD per 1M input tokens; 0 = use the built-in table in ai/llm.py
    BEDROCK_PRICE_OUT_PER_M: float = 0.0  # USD per 1M output tokens
    JUDGE_PROVIDER: str = ""
    JUDGE_MODEL: str = ""
    PROMPT_PINS: str = ""  # e.g. "cv_extract=1,agent_system=1"; empty = latest version

    # Optional second pass of ai.redact (X23, docs/EXPERIMENTS.md): after the rules, a tiny local Ollama model
    # lists the names they missed. off | llm. It only ever removes names, and fails open (rules output kept).
    REDACT_SECOND_PASS: str = "off"
    REDACT_LLM_PROVIDER: str = "ollama"  # ollama (local) | bedrock (own AWS account, REDACT_LLM_MODEL = model id)
    REDACT_BEDROCK_REGION: str = "ca-central-1"
    REDACT_LLM_MODEL: str = "qwen2.5:0.5b"
    REDACT_LLM_BASE_URL: str = ""  # empty = http://localhost:11434
    REDACT_LLM_TIMEOUT_S: int = 8  # a slower answer is dropped: the rules-only result is used
    REDACT_LLM_SCOPE: str = "cv"  # cv = the whole redacted CV | lines = only lines that may hold a name (X24)

    EMBED_PROVIDER: str = "fake"  # fake | fastembed | bedrock_titan
    EMBED_DIM: int = 0  # 0 = the embedder's own size (384); bedrock_titan accepts 256, 512 or 1024 (default 1024)
    BEDROCK_EMBED_REGION: str = "ca-central-1"  # bedrock_titan: where Titan Text Embeddings V2 is called
    BEDROCK_EMBED_MODEL: str = "amazon.titan-embed-text-v2:0"
    EMBED_MODEL: str = "BAAI/bge-small-en-v1.5"
    # Persistent embedding cache (table embedding_cache): auto = on for every embedder except `fake` | on | off
    EMBED_CACHE: Literal["auto", "on", "off"] = "auto"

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
    # True: the feed answers at once with the matches already scored and ranks the rest in a background thread
    # (services/ranking.py). False: the feed scores everything before it answers (tests, scripts).
    BACKGROUND_RANKING: bool = True
    INGEST_LIVE: bool = False  # fetch the public boards in ingest/sources.yaml; off = fixture only (tests, CI)
    LOCAL_POSTINGS_JSONL: str = ""  # your own postings file, outside the repo; set = the "local" source is on
    # Per-user ingest (ingest/queries.py): the daily run builds one query per (title, place) from every user's
    # target titles and accepted suggested roles, deduped and capped. Boards have no search parameter, so a query
    # is a title filter on what one fetch per board returns; INGEST_QUERY_FILTER=true stores only postings that
    # match a query (saves extraction cost; the fixture catalog stays whole while it is off).
    INGEST_USER_QUERIES: bool = True
    INGEST_MAX_QUERIES_PER_RUN: int = 40
    INGEST_QUERY_FILTER: bool = False
    # "Roles you might also fit": the taxonomy always runs; true = the refresh button may also ask the LLM
    # (prompts/role_suggest, redacted profile only, counts against the LLM_RATE_LIMIT_* limits).
    ROLE_SUGGEST_LLM: bool = False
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

    @property
    def admin_emails(self) -> set[str]:
        """ADMIN_EMAILS as a set of lower-case addresses (empty set when the setting is empty)."""
        return _email_set(self.ADMIN_EMAILS)

    def is_admin_email(self, email: str) -> bool:
        """True when ADMIN_EMAILS lists this address (case and surrounding spaces ignored)."""
        return email.strip().lower() in self.admin_emails

    def email_allowed(self, email: str) -> bool:
        """True when ALLOWED_EMAILS is empty, lists this email, or lists its "@domain"."""
        entries = _email_set(self.ALLOWED_EMAILS)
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


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
_log = logging.getLogger("calibrada.config")


def bind_host(argv: list[str] | None = None) -> str | None:
    """The address uvicorn was told to listen on (`--host X`, `--host=X` or UVICORN_HOST), else None.

    None means uvicorn's own default, 127.0.0.1 (only this machine), or that the app was not started by uvicorn
    (tests, scripts)."""
    args = sys.argv if argv is None else argv
    for i, arg in enumerate(args):
        if arg == "--host" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--host="):
            return arg.split("=", 1)[1]
    return os.environ.get("UVICORN_HOST") or None


def weak_secret(s: Settings) -> bool:
    secret = s.JWT_SECRET.strip()
    return secret.lower().startswith("change-me") or len(secret) < MIN_JWT_SECRET_CHARS


def check_secrets(s: Settings, host: str | None = None) -> None:
    """Refuse to start a server whose JWT_SECRET is the example placeholder or shorter than MIN_JWT_SECRET_CHARS:
    anyone who knows it could sign their own tokens. The error names the key and the fix, never the value.

    - APP_ENV other than dev/test (a deployment): always refused.
    - APP_ENV=dev (the default, so a server that forgets APP_ENV lands here): refused when `host` (where uvicorn
      listens, see bind_host) is reachable from other machines, e.g. 0.0.0.0 in Docker; on localhost it starts
      with a loud warning in the log.
    - APP_ENV=test (the test suite, CI): accepted silently.
    """
    env = s.APP_ENV.strip().lower()
    if env == "test" or not weak_secret(s):
        return
    fix = ("Set a random secret, for example the output of `openssl rand -hex 32`, in the server's environment or "
           ".env, then start the API again.")
    weak = f"JWT_SECRET is the example placeholder or shorter than {MIN_JWT_SECRET_CHARS} characters"
    if env not in DEV_ENVIRONMENTS:
        raise RuntimeError(f"{weak}, and APP_ENV={s.APP_ENV.strip() or '(empty)'} is not dev or test. {fix}")
    if host is not None and host.strip().lower() not in LOOPBACK_HOSTS:
        raise RuntimeError(f"{weak}, and the API listens on {host}, which other machines can reach. Listen on "
                           f"127.0.0.1 for local development, or: {fix}")
    _log.warning("JWT_SECRET is the example placeholder or too short (APP_ENV=dev). Fine on this laptop only: "
                 "anyone who knows it can sign in as any user. Never expose this API to a network as it is.")


@lru_cache
def get_settings() -> Settings:
    """Cached settings. Tests call `get_settings.cache_clear()` after changing env vars."""
    return Settings()
