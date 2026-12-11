# Setup

Two ways to run the app. Pick one.

| | Docker (primary) | No Docker (fallback) |
|---|---|---|
| Needs | Docker Desktop / Engine (+ any Python 3 to run `scripts/dev.py`) | Python 3.12, Node 22 |
| Database | PostgreSQL + pgvector in a container | SQLite file `var/calibrada.db` |
| Start | `python scripts/dev.py up` -> http://localhost | `python scripts/dev.py setup && python scripts/dev.py db && python scripts/dev.py dev` -> http://localhost:5173 |
| Good for | the demo, deploy, testing like production | coding with hot reload, laptops without Docker |

If you have no Python at all, the Docker path also works directly:
`cp .env.example .env && docker compose -f infra/docker-compose.yml --env-file .env up -d --build`.

`python scripts/dev.py doctor` checks your machine and prints install hints for your OS.

## 1. Install the tools

### Windows 10/11

```powershell
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS          # Node 22
winget install Git.Git
winget install Docker.DockerDesktop       # optional for the fallback path; needs WSL 2
winget install Ollama.Ollama              # optional, local LLM
```

Open a **new** terminal afterwards so `python`, `node` and `npm` are on PATH. Use `python`, not
`python3`, on Windows. If `python` opens the Microsoft Store, disable the "App execution alias"
for python in Settings > Apps > Advanced app settings.

### macOS

```bash
brew install python@3.12 node@22 git
brew install --cask docker                # optional
brew install ollama                       # optional
```

### Linux (Ubuntu/Debian)

```bash
sudo apt install python3.12 python3.12-venv git     # or use pyenv / uv
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/master/install.sh | bash && nvm install 22
curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker $USER   # optional, log out/in after
curl -fsSL https://ollama.com/install.sh | sh                             # optional
```

## 2. First run

```bash
git clone <repo-url> autocv-calibrada && cd autocv-calibrada
python scripts/dev.py up        # Docker path
# or
python scripts/dev.py setup     # no-Docker path: .venv + pip + npm ci + .env
python scripts/dev.py db
python scripts/dev.py dev
```

Sign in with "Continue as Ana (demo)" or "Ben (demo)". Run the checks with
`python scripts/dev.py test` (ruff + layer rules + pytest), `python scripts/dev.py arch` (layer rules + copy-paste detector) and `python scripts/dev.py eval`.

For a demo server, `DEMO_LOGIN=true` shows Ana, Ben and "New user (demo)"; add `DEMO_RESET=true` to let the deck's
auto demo put Ana and Ben back to their seeded state with `POST /demo/reset` (404 when off). A new account starts at
the CV step of `/welcome` (upload, confirm facts), then the preference questions; until a fact is confirmed the Radar
feed is empty.

To use PostgreSQL without running the whole app in Docker: set
`DATABASE_URL=postgresql+psycopg://calibrada:calibrada@localhost:5432/calibrada` in `.env`;
`python scripts/dev.py db` then starts only the `db` container before migrating.
Or leave `.env` alone and run `python scripts/dev.py up-pg`: it starts the `db` container, waits for its
healthcheck, migrates and seeds it, and prints the `DATABASE_URL` to run the API on it (README, "Run the
production stack locally").

## 3. Choose an LLM (`.env`)

Default is `LLM_PROVIDER=fake`: deterministic rules, no downloads, used by all tests and CI.
Switch in your own `.env` only. Restart the API after changing `.env`.

| Option | `.env` | Notes |
|---|---|---|
| Small local model (any laptop) | `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:1.7b` (or `qwen3:0.6b`), `LLM_BASE_URL=http://localhost:11434` | `ollama pull qwen3:1.7b`. Fast but makes more JSON mistakes. |
| Mid local model | `LLM_MODEL=qwen3:4b` | ~3 GB, ok on 16 GB RAM; slow on CPU. |
| GPU | `LLM_MODEL=qwen3:8b` | needs ~6 GB VRAM. |
| Any API key | `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Groq: `https://api.groq.com/openai/v1` + `llama-3.1-8b-instant`; Gemini: `https://generativelanguage.googleapis.com/v1beta/openai` + `gemini-2.0-flash`; OpenRouter: `https://openrouter.ai/api/v1`; OpenAI: `https://api.openai.com/v1` + `gpt-4o-mini`. |
| A coding-assistant CLI | `LLM_PROVIDER=cli`, `LLM_CLI_COMMAND=claude -p` (or another CLI that reads stdin and prints the answer) | Slowest; fine for a few extraction runs. |
| Ollama inside Docker | `docker compose -f infra/docker-compose.yml --env-file .env --profile ollama up -d`, then `LLM_BASE_URL=http://ollama:11434` and `docker compose ... exec ollama ollama pull qwen3:1.7b` | CPU only unless you configure GPU passthrough. |

Optional: `JUDGE_PROVIDER` / `JUDGE_MODEL` use a different model for LLM-as-judge.

### Real AI with one command (`--real-ai`)

The key never goes in `.env` or the repo. Keep it in a small wrapper script outside the repo that exports
`LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL` and `LLM_API_KEY` and then runs its arguments (`exec "$@"`), and
start the API through it:

```bash
<your-wrapper> python scripts/dev.py api --real-ai      # or: dev --real-ai (API + web)
```

It prints the model in use (`real AI: claude-haiku-5-5 (openai_compat at api.anthropic.com) ...`), switches
embeddings to fastembed, and for Anthropic's endpoint turns off `LLM_JSON_MODE` and `LLM_SEND_TEMPERATURE`
(it takes neither). Rules, gates and redaction are unchanged: the CV reaches the model only after
`ai/redact.py`, and prompts and CV text are never logged. Without the variables it refuses and says why;
without `--real-ai` the API runs whatever `.env` says (the fake by default). The app shows the mode where the
AI is used: "AI: Claude Haiku" on the CV upload and in the assistant, "AI: offline demo" with the fake.

A database seeded with the fake embedder has vectors fastembed can't be compared with. Rebuild them once after
switching (and again with plain `reembed` when going back): `<your-wrapper> python scripts/dev.py reembed --real-ai`.

The deck's demo server takes the same flag: `<your-wrapper> python3 docs/slides/demo/serve.py --real-ai`. Its
default stays the offline fake, so the live demo never needs the venue's network.

### What works on small models

What `ai/llm.py` does for you (covered by `tests/unit/test_llm_providers.py`). No accuracy numbers here:
compare models with experiment X12 (`evals/experiments.yaml`) on your own machine. The team's run (Claude Haiku vs
Sonnet on Anthropic's endpoint; Haiku kept) is in `docs/EXPERIMENTS.md`, X12.

- **Qwen3 thinking.** With `LLM_PROVIDER=ollama` and a `qwen3*` model, `/no_think` is added to the system
  prompt. `<think>...</think>` blocks are removed anyway, also when the opening tag was cut off or the
  block never closes (everything up to the line where the JSON starts is dropped).
- **Anthropic (OpenAI-compatible endpoint).** `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL=https://api.anthropic.com/v1`,
  your key in `LLM_API_KEY`, and `LLM_JSON_MODE=false`, `LLM_SEND_TEMPERATURE=false`. That endpoint rejects
  `response_format: json_object` and `temperature` on newer models; the prompt plus the JSON retry still work.
- **Amazon Bedrock.** `LLM_PROVIDER=bedrock`, `LLM_MODEL=<model or inference-profile id>` (for example
  `amazon.nova-micro-v1:0` with `BEDROCK_REGION=us-east-1`, or `global.amazon.ergo-1.0` with `ca-central-1`), and
  no key in `.env`: boto3 uses the standard AWS chain (`AWS_PROFILE=<profile>` locally, the instance role on EC2).
  It calls `converse` with the system prompt, `temperature` (not sent to Ergo, which rejects it; `BEDROCK_SEND_TEMPERATURE=false` does the same for any model) and `BEDROCK_MAX_TOKENS` (default 8192, because
  reasoning models such as Ergo spend output tokens thinking before the answer; only `text` blocks are read).
  There is no JSON mode: the prompt asks for one JSON object and the usual parse and one retry apply.
  Throttling and 5xx errors are retried with backoff (`BEDROCK_MAX_RETRIES`); errors show as `bedrock: <code>`.
  Cost is logged per call (`llm.call` event, `cost_usd`) for models in the price table in `ai/llm.py`, or from
  `BEDROCK_PRICE_IN_PER_M` / `BEDROCK_PRICE_OUT_PER_M`. `JUDGE_PROVIDER=bedrock` works too. Embeddings stay
  `fastembed` (bge-small, 384 dims) by default; Titan is the second real embedder, see "Embedders" below.
  Tests (`tests/unit/test_bedrock_provider.py`) use botocore's Stubber, so no network or credentials.
- **Context size.** `ollama` uses Ollama's native `/api/chat` with `num_ctx=LLM_NUM_CTX` (default 8192). Ollama's own
  default is 4096 tokens and it cuts longer prompts **without an error**; an extraction prompt with examples is
  ~1.5k tokens before the posting starts. qwen3:8b with 8192 fits fully on an 8 GB GPU. A prompt that fills the
  context logs a warning. (A `/v1` at the end of `LLM_BASE_URL` is ignored, so old `.env` files still work.)
- **JSON.** `ollama` sends `format: json` and `temperature: 0`; `openai_compat` sends `temperature: 0` and `response_format: {"type": "json_object"}`.
  Prose or ``` fences around the object are tolerated. Invalid JSON gets exactly one retry that names the
  failing fields (for example `facts: Input should be a valid list`), then `LLMError`.
- **`cli` provider.** It cannot set the temperature; it only adds "reply with one JSON object" to the prompt.
- **Errors.** A rate limit or server error shows as `openai_compat: HTTP 429` (status only, never the reply
  body) in `llm_calls.error`; check that table before blaming the prompt.
- **Cache.** Same provider, model, prompt version and input = answered from `var/llm_cache` without a call.
  Set `LLM_CACHE=off` when you time a model, or every second run looks instant. `python -m evals.x19_cache`
  measures it (calls, cache hits, time, identical metrics); see X19 in `docs/EXPERIMENTS.md`.
- **MLflow (optional).** `pip install -r requirements-extras.txt`, then run evals as usual and open
  `mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db` from the repo root (`mlruns/` is git-ignored;
  `MLFLOW_TRACKING_URI` points it elsewhere). Every eval run becomes an MLflow run in the experiment
  `calibrada-<suite>`: the suite's metrics, and as parameters the suite, variant, `--tag`, `PROMPT_PINS`,
  LLM/judge/embedding provider and model, `LLM_CACHE`, dataset hash, git sha and our run id. The experiment
  runner, X19, the model zoo and `agree` log there too (see `docs/EXPERIMENTS.md`). `MLFLOW_DISABLE=true` or
  mlflow not installed = nothing is logged; an MLflow error only logs a warning, the eval still records to
  `runs.jsonl` and the `eval_runs` table.

Embedders. `EMBED_PROVIDER=fake | fastembed | bedrock_titan`. `bedrock_titan` calls Amazon Titan Text Embeddings
V2 (`BEDROCK_EMBED_MODEL=amazon.titan-embed-text-v2:0`) in `BEDROCK_EMBED_REGION` (default `ca-central-1`) with the
standard AWS credential chain; `EMBED_DIM` is 256, 512 or 1024 (default 1024). Every stored vector records the model
and size that made it (`embed_model`, `embed_dim`), so vectors of 384 and 1024 dimensions can share the tables and
are never compared: a search reads only rows of the active embedder and raises `EmbeddingMismatch` when only other
rows exist. Switching is explicit: set the new `EMBED_PROVIDER` and run `python scripts/dev.py reembed`
(migration `0009_embedding_model_dim`; rows from before it are "legacy" until re-embedded). The RAG no-match floor
is per embedder (`DEFAULT_MIN_SCORE` in `ai/rag.py`; bedrock_titan 0.15, from `python -m evals.min_score_sweep`).

Real embeddings: `pip install -r requirements-extras.txt`, then `EMBED_PROVIDER=fastembed`
(BAAI/bge-small-en-v1.5, ~130 MB, downloaded on first use, ONNX, no torch). Stored chunks are
only re-embedded when a posting changes, so after switching embedder delete `var/calibrada.db`
(or run `python scripts/dev.py down -v` for Docker) and seed again; vectors from two embedders
must never be mixed. For Docker builds pass
`EMBED_PROVIDER=fastembed` in `.env`; the image then downloads the model at build time.

Human-label evaluation (`data/labels/labels_human.csv`, `ml/reports/matching_report.md`):
`python -m evals.calibrate_human` (DEV grid search) and `python -m evals.analyze_human` (frozen
configuration on TEST) write their prediction CSVs to the git-ignored `var/human-calibration/`.
The figures need pandas and matplotlib from `requirements-extras.txt`; then
`python -m evals.plot_human_results` redraws `ml/reports/figures/human_*.png`.

## 4. Google sign-in (optional)

The Google button only appears when `GOOGLE_CLIENT_ID` is set. No client secret is needed (the
browser gets an ID token; the API verifies it).

1. https://console.cloud.google.com/ > create a project > "APIs & Services" > "OAuth consent screen":
   External, app name, your email; add yourself as a test user.
2. "Credentials" > "Create credentials" > "OAuth client ID" > type **Web application**.
3. "Authorized JavaScript origins": `http://localhost:5173` (no-Docker dev), `http://localhost`
   (Docker) and `http://localhost:8765` (the slide-deck demo server). Add the deployed origin later, e.g. `https://203-0-113-5.sslip.io`. No redirect URIs needed.
4. Copy the client ID (`...apps.googleusercontent.com`) into `.env` as `GOOGLE_CLIENT_ID=` and restart.

"Error 400: origin_mismatch" means the page's exact origin (scheme + host + port) is not in step 3. A new origin can take a few minutes to start working after you save it.

The button follows the app's light or dark theme and spans the form column (Google caps it at 400 px).

## 5. Slack digest (optional)

Create an Incoming Webhook in a Slack workspace you own and set `SLACK_WEBHOOK_URL`. Without it
nothing is posted and the API log only notes the digest's size (`slack.not_configured`). `SCHEDULER_ENABLED=true` runs ingest + digest at `INGEST_CRON` (UTC).

## 6. Test with your own postings (optional)

To see how AutoCV ranks jobs you are actually looking at, point it at a JSONL file of your own postings.
**Keep the file outside the repo**, for example `~/autocv-local/my_postings.jsonl`. `.gitignore` also ignores
`autocv-local/` and `*.local.jsonl` as a guard, but the safest place is still outside the repo.

1. Write one JSON object per line, in the shape of `data/fixtures/postings.jsonl`. You need `source_id`,
   `title`, `company` and `description`. These are optional: `url`, `location_text`, `city`, `province`,
   `country`, `work_mode`, `salary_min`/`salary_max`/`salary_currency`/`salary_unit`,
   `posted_at` (or `published_at`) and `deadline`. A missing or null field is parsed from the text, as for
   a live board.
2. Set `LOCAL_POSTINGS_JSONL=/path/to/my_postings.jsonl` in `.env`. Setting the path turns the `local`
   source on. Clearing it turns the source off again. Alternatively, set `local_file: {enabled: true, path: ...}` in
   `ingest/sources.yaml`, but don't commit that change.
3. Run `python -m ingest.pipeline`. The postings go through the same normalize, dedupe and lifecycle
   steps as every other source, with no network. Lines that aren't valid postings are skipped and
   counted in the source's health.

Only put public posting fields in this file (title, company, location, pay, description), never notes or
personal data.

## 7. Logs: when something goes wrong

Errors in the app end with "(trace <id>)". Run `grep <id> var/logs/app.jsonl` to see every log line of that
request: what it did, how long each step took and where it failed. `LOG_LEVEL`, `LOG_FORMAT` and `LOG_DIR` are
in `.env`. Full guide, and what is never logged: [OBSERVABILITY.md](OBSERVABILITY.md).
