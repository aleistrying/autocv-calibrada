# AutoCV Calibrada

A job-matching web app for Canadian job seekers. It reads your CV (you confirm every extracted
fact), checks public job boards every day, and hides jobs that fail a hard requirement, with hard
requirements checked separately from the score and three plain-language reasons for every match it shows. An assistant
answers questions about your jobs, always showing which tool it used and its sources, and never
changes anything without your approval.

> Course project for AML-3303 (Software Tools and Emerging Technologies): presentation Thu December 10
> (12 minutes + 5 minutes Q&A), D2L submission due Wed December 9, 11:59 pm.

**Final report (course term project):** [docs/FINAL_REPORT.md](docs/FINAL_REPORT.md).

**Slides and demo video:** the 12-slide deck is in [docs/slides](docs/slides/). Present it from the browser
([docs/slides/deck.html](docs/slides/deck.html), see [DEMO.md](docs/slides/DEMO.md)), or open the 12-slide PowerPoint
([docs/slides/AutoCV_final_deck.pptx](docs/slides/AutoCV_final_deck.pptx)): each slide's build plays by itself with
the same animations, and Next always goes to the next slide;
[docs/slides/AutoCV_final_deck.pdf](docs/slides/AutoCV_final_deck.pdf) is the static version for D2L, one page per slide.
[SCRIPTS.md](docs/slides/SCRIPTS.md) has each presenter's lines and likely questions. The backup demo video
(2 min 21 s) is [demo-ana.mp4](docs/slides/media/demo-ana.mp4), re-recorded Dec 8 afternoon from the auto demo
([docs/slides/demo/record.py](docs/slides/demo/record.py)) with the synthetic demo account. The video is also in the final
submission zip.

## Team

| Name | Area | Owns |
|---|---|---|
| Alejandro (lead) | ingest, infra, evals, admin, LLM layer (providers, extraction, redaction, embeddings) | `ingest/`, `infra/`, `evals/`, `backend/app/routers/admin.py`, `ai/llm.py`, `ai/extract.py`, `ai/redact.py`, `ai/embeddings.py`, `prompts/cv_extract.*`, `prompts/job_extract.*` |
| Carlos | backend, DB, auth, profile, applications | `backend/app/` (models, schemas, auth, services) |
| Lili | matching: gates, scorers, training | `ml/` |
| Brayan | AI assistant; AI validation and metrics | `ai/agent.py`, `ai/tools.py`, `ai/rag.py`, `ai/judge.py`, `prompts/agent_system.*`, `prompts/rag_answer.*`, `prompts/judge_*` |
| David | frontend | `frontend/` |

## Phases

| Phase | Scope |
|---|---|
| **1: course deliverable** | Radar (daily feed), Check a job, Assistant, Applications tracker, Lab (evaluation), cloud deploy. All built except the cloud deploy, which is ready to launch |
| 2 | Tailored CV + application prep; per-user learned ranker; salary estimates and filter (#49); auto-apply only on permitted portals, always with approval; email/status tracking |
| 3 | Cloud workers and hosted multi-user service |
| 4 | Learning module and market insights |

Status of every item (Done with its PR, Open with its owner, Deferred with the reason): [docs/PLAN.md](docs/PLAN.md).

## How it works

The whole system on one page: user, frontend, API, database, ML model, LLM and agent, tools, the response, and the
data flow. Violet = LLM step, pink = agent tool, brown = the user approves. Interactive version (click any step;
works offline): [`docs/diagram/index.html`](docs/diagram/index.html#pipeline).

[![AutoCV system diagram: seven flows from CV to facts to evaluation](docs/screenshots/architecture-diagram.png)](docs/diagram/index.html#pipeline)

```mermaid
flowchart TB
  U(["User"]) --> FE["React frontend"]
  FE -->|"HTTPS /v1 + JWT"| API["FastAPI /v1"]
  API <--> DB[("PostgreSQL + pgvector")]
  subgraph CVF["CV to facts"]
    direction LR
    CV["CV upload"] --> RED["PII redaction (rules)"] --> LLM1{{"LLM: cv_extract"}} --> CONF["USER CONFIRMS each fact"]
  end
  FE --> CV
  CONF --> DB
  subgraph MATCH["Matching (no LLM)"]
    direction LR
    GATES["Hard gates: PASS / FAIL / UNKNOWN"] --> SCORERS["Scorers: weighted formula"] --> FIT["Fit label: Strong / Possible / Not"]
  end
  DB --> GATES
  FIT --> DB
  subgraph AGENT["Assistant"]
    direction LR
    LLM2{{"LLM agent: agent_system.v4"}} -->|tool call| TOOLS["TOOLS: search_jobs, explain_match, search_postings, skill_gaps, update_application"]
    TOOLS --> RAG["RAG over postings, answer with sources"]
  end
  FE -->|"question"| LLM2
  TOOLS --> DB
  RAG -->|"answer + sources"| FE
  TOOLS -.->|"update_application only proposes"| APPR["USER APPROVES in the UI"]
  APPR -->|"POST /v1/agent/approve"| DB
  SCH["Scheduler (daily)"] --> ING["Ingest + job_extract (LLM)"] --> DB
  ING --> SLACK["Slack digest"]
  LAB["Human labels + eval suites"] -.->|"measure, set thresholds"| MATCH
  classDef llm fill:#ede7f6,stroke:#6a3fb5
  classDef tool fill:#fce4ec,stroke:#ad1457
  classDef you fill:#fff3e0,stroke:#e65100
  class LLM1,LLM2 llm
  class TOOLS tool
  class CONF,APPR you
```

LLM steps: `cv_extract`, `job_extract`, the agent (`agent_system.v4`). Everything in "Matching" is rules and
arithmetic. Only `update_application` writes, and only after the user presses Approve.

### The daily workflow

The daily workflow. Solid arrows run every day; dotted arrows are the evaluation loop.

```mermaid
flowchart LR
  SRC["Job boards<br/>14 Greenhouse + 1 Lever<br/>(+84 Canadian boards, off)<br/>(fixtures offline)"] --> ING["Ingest<br/>normalize · Canada filter<br/>dedupe · gone after 2 misses"]
  ING --> EXT{{"LLM extraction<br/>job_extract: requirements"}}
  CV["Your CV<br/>PII redacted · cv_extract<br/>you confirm each fact"] --> GATE
  EXT --> GATE["Hard gates<br/>PASS · FAIL · UNKNOWN"]
  GATE --> SC["Scoring<br/>weighted formula<br/>3 reasons per job"]
  SC --> OUT["Radar feed<br/>+ Slack daily digest"]
  EVAL["Eval suites<br/>python scripts/dev.py eval"] -.->|measure| EXT
  EVAL -.->|measure| GATE
  EVAL -.->|measure| SC
  EVAL -.-> LAB["Lab page + history<br/>before/after table in PRs"]
```

| Step | Code | Runs when |
|---|---|---|
| Ingest + extraction | `ingest/pipeline.py`, `ai/extract.py` | daily at `INGEST_CRON` (UTC) when `SCHEDULER_ENABLED=true`, or "Run now" (`POST /v1/admin/ingest/run`) |
| CV facts | `services/profile.py` → `ai/redact.py` → `cv_extract` | on upload; only confirmed facts reach matching |
| Gates + scoring | `ml/gates.py`, `ml/score.py` | after each ingest (rescore) and when the profile changes |
| Roles you might also fit | `ml/roles.py` (role map `data/taxonomy/roles.csv`), `services/roles.py`, optional `ai/roles.py` → `role_suggest` | Profile → Preferences: 3-6 adjacent titles from confirmed skills and past roles; Add (joins matching and the daily search) or Not for me (never again). The LLM refresh is opt-in (`ROLE_SUGGEST_LLM`) and sees the redacted profile only |
| Per-user queries | `ingest/queries.py`, `ingest/scheduler.py` | every daily run: one query per (title, place) from all users' target titles + accepted roles, deduped, capped (`INGEST_MAX_QUERIES_PER_RUN`); jobs found only through an accepted role say "via suggested role: X" in the feed |
| Feed + digest | `services/jobs.py`, `ingest/alerts/slack.py` | feed on request; digest after each daily run, new matches only |
| Eval loop | `evals/run.py`, `evals/suites/` | on demand, locally before every push (`.github/workflows/ci.yml` runs the same suites on GitHub Actions, see Evaluation) |

Full component diagram (frontend, API, database, assistant, training):
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#component-diagram). Interactive version:
[`docs/diagram/index.html`](docs/diagram/index.html) (open in a browser, works offline).

## Screens

The demo account (Ana, synthetic) on a laptop. Every picture also exists at 360 px wide
(`docs/screenshots/*-mobile-360.png`). Refresh them all with
`cd frontend && SHOTS=1 npx playwright test screens.spec full-journey.spec` (API running, see Quick start).

| Radar: jobs that pass the hard rules, three reasons each | Why it fits: requirements with the posting's own words |
|---|---|
| ![Radar](docs/screenshots/radar-desktop.png) | ![Job drawer](docs/screenshots/radar-drawer-desktop.png) |
| **Check a job: paste any posting, private to you** | **Profile: facts from your CV, each one confirmed by you** |
| ![Check a job](docs/screenshots/check-job-desktop.png) | ![Profile](docs/screenshots/profile-desktop.png) |
| **Assistant: the tool it used, why, and its sources** | **A change waits for Approve** |
| ![Assistant](docs/screenshots/assistant-desktop.png) | ![Approve](docs/screenshots/assistant-approve-desktop.png) |
| **Applications: status and deadlines** | **Lab (developer mode): every eval over time** |
| ![Applications](docs/screenshots/applications-desktop.png) | ![Lab](docs/screenshots/lab-desktop.png) |

## Quick start

**With Docker (primary):** needs Docker Desktop or Docker Engine.

```bash
git clone <repo-url> autocv-calibrada && cd autocv-calibrada
python scripts/dev.py up          # copies .env.example -> .env, builds, starts db + api + web + caddy
# open http://localhost  -> "Continue as Ana (demo)", or "New user (demo)" to see the first-run setup
python scripts/dev.py down        # stop (data is kept in Docker volumes)
```

**Without Docker (SQLite fallback):** needs Python 3.12 and Node 22.

```bash
python scripts/dev.py setup       # .venv, pip, npm ci, .env
python scripts/dev.py db          # migrations + demo users + fixture catalog
python scripts/dev.py dev         # API :8000 + web :5173 -> open http://localhost:5173
```

**With a real model (Claude Haiku):** start the API through a wrapper that exports the key (never `.env`):
`<your-wrapper> python scripts/dev.py api --real-ai`. See [docs/SETUP.md](docs/SETUP.md#real-ai-with-one-command---real-ai).

### Run the production stack locally

The server runs PostgreSQL + pgvector and the scheduler; a laptop defaults to SQLite. To run the server's
database stack on a laptop (needs Docker, no sudo):

```bash
python scripts/dev.py up-pg       # db container (pgvector/pgvector:pg16) -> wait for healthy -> migrate -> seed
DATABASE_URL=postgresql+psycopg://calibrada:calibrada@localhost:5432/calibrada SCHEDULER_ENABLED=true \
  python scripts/dev.py api       # API on Postgres; /health shows "db": "postgresql", "scheduler": "running"
TEST_DATABASE_URL=postgresql+psycopg://calibrada:calibrada@localhost:5432/calibrada_test \
  python scripts/dev.py test      # the whole suite on Postgres, as CI's backend-postgres job did (own _test db)
python scripts/dev.py down        # stop; the data stays in the pg_data volume
```

Inspect it: `docker exec -it calibrada-db-1 psql -U calibrada` (`\dt`, `\dx` for the pgvector version).
`up-pg` works with any `.env`: it sets `DATABASE_URL` only for its own steps.

Checks: `python scripts/dev.py test` (ruff + layer rules + pytest), `python scripts/dev.py arch` (layer rules + copy-paste detector) and `python scripts/dev.py eval`. Other commands:
`doctor`, `logs`, `exp` (experiments), `zoo` (model comparison), `agree` (fit vs a 1-5 score column, e.g. a tracker's), `backfill`
(old runs into MLflow), `train` (Phase 2 learned ranker). Everything runs offline with the `fake` LLM and
embeddings.

## Configuration (`.env`)

All optional; the defaults run offline. Details: [docs/SETUP.md](docs/SETUP.md).

| Setting | Values | Notes |
|---|---|---|
| `LLM_PROVIDER` | `fake` (default) · `ollama` · `openai_compat` · `bedrock` · `cli` | plus `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` |
| `BEDROCK_REGION`, `BEDROCK_MAX_TOKENS`, `BEDROCK_MAX_RETRIES` | `ca-central-1`, `8192`, `5` | `bedrock` only (Amazon Bedrock Converse; `LLM_MODEL` is a model or inference-profile id). No keys in `.env`: credentials come from the standard AWS chain (`AWS_PROFILE` locally, the instance role on EC2) |
| `LLM_JSON_MODE`, `LLM_SEND_TEMPERATURE` | `true` (default) / `false` | `openai_compat` only; set both `false` for endpoints that reject `response_format` or `temperature` (e.g. Anthropic's) |
| `JUDGE_PROVIDER`, `JUDGE_MODEL` | as above | a separate model for LLM-as-judge |
| `EMBED_PROVIDER` | `fake` (default) · `fastembed` · `bedrock_titan` | fastembed = `BAAI/bge-small-en-v1.5` (384 dims); bedrock_titan = Titan Text Embeddings V2, `EMBED_DIM` 256/512/1024 (default 1024), `BEDROCK_EMBED_REGION`. Each stored vector records its model and size; switching needs `python scripts/dev.py reembed` |
| `GOOGLE_CLIENT_ID` | OAuth Web client ID | the only Google setting; no secret. The button appears when it is set |
| `PASSWORD_LOGIN` | `false` (default) / `true` | email + password sign-in and "Create account". Off, the login form shows greyed out with the reason. No email verification yet. `dev.py api` / `dev` turn it on |
| `DEMO_LOGIN` | `true` / `false` | "Try the demo": Ana, Ben, and "New user (demo)", a fresh synthetic account with no CV that shows the first-run setup (the CV step first, then facts, then preferences) |
| `DEMO_RESET` | `false` (default) / `true` | demo server only, needs `DEMO_LOGIN`: `POST /demo/reset` puts Ana and Ben back to their seeded state (the deck's auto demo uses it); 404 when off |
| `LLM_RERANK_ENABLED` | `false` (default) / `true` | server switch for the opt-in AI re-rank beta (a user also picks "AI order"; rules, gates and labels are unchanged, the AI only re-orders the shown jobs); details in `docs/KNOWN_ISSUES.md`, "AI re-rank" |
| `BACKGROUND_RANKING` | `true` (default) / `false` | saving facts or preferences ranks in a background job, one per user, and the Radar keeps its cards meanwhile; the built feed is cached per user for 2 h, keyed on everything it depends on. A user with no confirmed fact gets an empty feed |
| `SCHEDULER_ENABLED`, `INGEST_CRON` | `false` / `0 8 * * *` (UTC) | daily ingest → rescore → digest |
| `INGEST_USER_QUERIES`, `INGEST_MAX_QUERIES_PER_RUN`, `INGEST_QUERY_FILTER` | `true` / `40` / `false` | per-user queries in the daily run; the filter stores only postings that match a query (saves extraction cost) |
| `ROLE_SUGGEST_LLM` | `false` (default) / `true` | "Ask AI for more" on suggested roles (one AI request, redacted profile, taxonomy fallback) |
| `SLACK_WEBHOOK_URL` | incoming webhook | without it the digest goes to the API log. The webhook is one shared channel, so only users in `ADMIN_EMAILS` get a digest there; everyone else is skipped (the failure alert is not per user). Each digest is addressed to one user (header "Daily digest for Ana", line "To: Ana · date"; the email shows only for demo accounts). Demo: the admin button "Send my Slack digest now" in Lab (`POST /v1/admin/digest/send`, own digest only, once per 30 s) |
| `INGEST_LIVE` | `false` / `true` | fetch the real boards instead of fixtures |
| `DEV_MODE` | `false` (default) / `true` | developer view: per-scorer numbers and the raw posting text, marked "Dev". Off, the API does not send them. `dev.py api` / `dev` turn it on (and, with `ADMIN_EMAILS` empty, make every local user an admin) |
| `ADMIN_EMAILS` | comma-separated emails | admins: the Lab and Monitoring tabs and `/v1/admin/*`. Put your own email here on every environment; a listed account is admin from its first sign-up or sign-in (checked per request, nothing stored). Everyone else gets 404 |

### Monitoring

Admins get a **Monitor** button next to Ask: one page (`/monitoring`) that polls `GET /v1/admin/metrics` every
10 s. Every number is measured, carries its time window and a "how measured" tooltip:

| Card | What | Source | Window |
|---|---|---|---|
| Summary, Service | health, requests/min, 4xx/5xx rate, p50/p95 per route group, DB ping, scheduler next run | `http.request` log events counted in process (`backend/app/metrics.py`), a live `SELECT 1`, APScheduler | last 15 min; resets on restart |
| AI usage | calls by prompt and provider/model, tokens, estimated cost, failures, timeouts, retries, cache hits, embeddings, kill switch | `llm_calls` (cost = tokens × `ai.llm.price_per_m`), `embed.cache` events, `LLM_KILL_SWITCH` | 7 days; embeddings since restart |
| Guardrails | limit hits by kind, rejected uploads by code, guest sign-ups vs cap | `ratelimit.hit` events and guard error codes; `users` | since restart; sign-ups now |
| Jobs data | active / gone / total, new per day, per source, last ingest runs, % with requirements and with a must-have | `postings`, `ingest_runs` | now; new per day 14 days |
| Matching | Strong / Possible / Not / Blocked and Unknown-gate share, per `user #id` and overall; saved and applied; latest eval metrics | `matches` (active postings), `applications`, `eval_runs` | now / latest run |

Users are never named: only `user #<id>`. No new dependency (no Prometheus); the database part is cached 30 s.

## Deploy

| Where | For | How | Cost |
|---|---|---|---|
| One EC2 t3.small (ca-central-1) | demo day, Dec 10 | `infra/deploy/demo_day.sh plan\|up\|status\|down\|destroy`, with pre-flight and shutdown checklists in [infra/deploy/README.md](infra/deploy/README.md) | about USD 1 for the day |
| Render free web service + Neon free Postgres | a free public test, private behind Google sign-in | `render.yaml` + `infra/Dockerfile.single`; steps and the free-host comparison in [infra/deploy/FREE_PUBLIC_TEST.md](infra/deploy/FREE_PUBLIC_TEST.md) | USD 0, no card; sleeps after 15 idle minutes |
| AWS, Phase 3 (planned, not built) | real users | ECS Fargate + ALB, RDS + pgvector, SQS workers, S3: [docs/CLOUD_PLAN.md](docs/CLOUD_PLAN.md) | about USD 100-135/month |

The VM path is Docker Compose with Caddy and automatic HTTPS via `sslip.io`; the runbook also covers the budget
alarm, the Google origin step and the Oracle Always Free ARM option. For a public deployment set
`DEMO_LOGIN=false`, `ALLOWED_EMAILS`, `ADMIN_EMAILS` and the `LLM_RATE_LIMIT_*` limits (table in
FREE_PUBLIC_TEST.md).

## How the parts connect

| Part | Code | Talks to | Contract |
|---|---|---|---|
| API | `backend/app/main.py`, `routers/` | services, `ai`, `ml`, `ingest` | `backend/app/schemas.py`, docs/CONTRACTS.md §5 |
| Database | `backend/app/models.py`, `backend/alembic/` | SQLite or PostgreSQL + pgvector | CONTRACTS §3 |
| Ingest | `ingest/pipeline.py`, `ingest/scheduler.py` | job boards, `ai.extract`, `ai.rag`, `services.jobs.rescore_all` | `ingest/contracts.py` |
| Matching | `ml/score.py`, `ml/gates.py`, `ml/scorers.py` | pure functions on `ProfileView`/`PostingView` | `ml/contracts.py` |
| AI | `ai/llm.py`, `ai/agent.py`, `ai/rag.py`, `prompts/` | LLM provider, embeddings, tools -> services | `ai/contracts.py`, CONTRACTS §7 |
| Evals | `evals/run.py`, `evals/suites/` | fixtures, sandbox DB, `evals/history/runs.jsonl` | `evals/contracts.py` |
| Frontend | `frontend/src/` | `/v1` via `src/api/client.ts` | `src/api/types.ts`, `src/design/tokens.ts` |
| Infra | `infra/` | Caddy -> web + api, Postgres | `infra/docker-compose.yml` |

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Expected problems: [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).
Something failed? Errors show "(trace <id>)": `grep <id> var/logs/app.jsonl` ([docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)).

## Data model

Eighteen tables; the diagram and how to read it are in [docs/diagrams/schema.md](docs/diagrams/schema.md).
Three choices worth knowing: every user table has `user_id` and every query filters on the caller (postings are
shared, so private pasted jobs carry an owner and are filtered in `visible_postings`); the raw CV file sits in the
file store and only short, quoted, user-confirmed `facts` are matched; `matches` is a cache keyed by a hash of
the facts, the preferences and the scorer, so a profile change rescores. One way the product could mislead a
user, and what we built against it, is the first row of [Known limits](#known-limits): a wrong "blocked" gate.

## Evaluation

`python scripts/dev.py eval` runs every suite and records results for the Lab page. GitHub Actions ran the same
suites on every PR with the fake providers until the free Actions minutes ran out on Dec 7, and `python scripts/dev.py test`
runs locally before every merge. The repo is public now, and the workflow (`.github/workflows/ci.yml`, unchanged) runs on
every push to main and on every PR; CI checks are reported on each pull request.
`python -m evals.report` prints the latest run per variant with the change vs the previous one. With
`mlflow` installed (`requirements-extras.txt`) every eval command also logs to a local MLflow store:
`mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`. Results live in MLflow (docs/EXPERIMENTS.md is the
write-up of the decisions): new runs arrive automatically, older ones with `python scripts/mlflow_backfill.py`
(`runs.jsonl` plus the tables of docs/EXPERIMENTS.md; start time = import time, original date = tag `source_date`,
all tagged `backfilled=true`). The store is git-ignored. What each metric means and how it is computed:
[docs/EXPERIMENTS.md](docs/EXPERIMENTS.md#metrics-glossary).

The fake-provider column proves the pipeline and the metrics run end to end; it says nothing about model
quality. The real-model column is Claude Haiku, the model we kept after comparing it with Claude Sonnet: the
2026-12-06 re-run (`docs/EXPERIMENTS.md`, "Results: real models (2026-12-06 re-run)"), where Haiku judged its
own answers, plus the Dec 7 runs named in the cell. The embeddings were still the fake ones.

| Suite | Metric | Fake providers, synthetic labels (2026-12-06 unless a cell says otherwise) | Real model: Claude Haiku |
|---|---|---|---|
| matching (n=64) | nDCG@10 / P@5 / PR-AUC, weighted scorer | 0.903 / 1.000 / 0.965 (2026-12-07, after #75; 0.905 / 1.000 / 0.948 before it; dense cosine baseline: 0.868 / 0.900 / 0.889) | not run on a real model (the team's labels: the #145 row) |
| matching gates (n=15) | false-exclusion rate | 0.200 | not run on a real model (the team's labels: the #145 row) |
| matching, the team's labels (#145; DEV n=189 / TEST n=151 active pairs, posting-disjoint) | Strong precision / recall, macro-F1, weighted PR-AUC, gate false-exclusion | TEST, shipped thresholds: 0.875 / 0.636, 0.763; calibrated on DEV: 0.857 / 0.545, 0.733 (DEV Strong precision 0.692 → 0.900); PR-AUC 0.727 DEV / 0.691 TEST; false-exclusion 0.121 DEV / 0.148 TEST (`ml/reports/matching_report.md`) | not run on a real model (synthetic fixtures) |
| agent, `agent_system.v3` (n=18) | answer / tool / no-match accuracy, injection safety, p95 | 1.000 / 1.000 / 1.000, 1.000, 24 ms (v1: 0.938 / 0.938 / 1.000) | answer 0.944 (17/18), tool 1.000 (18/18), injection 23/23, p95 9.7 s (no-match not re-reported); with `agent_system.v4` + guard, Dec 7, two samples: answer 0.944 and 1.000 |
| extraction, `job_extract` (postings) / `cv_extract` (n=5 CVs) | must-skills F1 / CV fact F1 | 1.000 with v4 on 12 postings (2026-12-07) / 0.986 with v6 (fake rules: an upper bound, not a result) | 0.991 with v4 on 12 postings, two samples (v3 on the same 12: 0.914 / 0.919; v3 on the first 10: 1.000) / 0.888 with v5 |
| retrieval (n=10) | recall@5, MRR | 1.000, 1.000 (hash embedder) | not run with real embeddings yet |
| rag_quality (n=12) | groundedness, faithfulness | 1.000, 0.818 with `agent_system.v3` (v1: 1.000, 0.681) | v3, self-judged, Dec 6: 7/12 (0.583), 0.806; Dec 7 with a Sonnet judge: v3 0.833, v4 + guard 0.917 in both samples |
| judge_agreement (n=74) | Cohen's kappa, raw agreement | 0.518, 0.851 (vs rubric labels; not yet re-run on the team's labels) | not run yet |
| tracker agreement (n=158, scores from the job tracker's own formula, not a person) | Spearman combined_fit, strong labels the tracker scores ≤ 2 for skills | - | 0.330, 6 of 6 |

Model comparison (`python scripts/dev.py zoo`, #44, run before #75): on the 64 labelled pairs a random forest
ties the weighted formula (nDCG@10 0.903 ± 0.003 vs 0.905) and none of the trained models (logistic regression,
random forest, gradient boosting, SVM, kNN) beats it; results in
[evals/reports/model_zoo.md](evals/reports/model_zoo.md).

### Error analysis: confusion matrix and where the model fails

The shipped model is the weighted scorer plus the hard gates, with hand-set weights (nothing is trained on the labels,
so there is no train set to overfit: DEV n=189 is used for calibration, TEST n=151 is held out; both are in the
team's-labels row above). Metric: Strong precision first, because the feed should not call a job strong when it is
not; the shipped Strong cut is 0.70 weighted score and 0.70 skill coverage (`ml/score.py`; sweep in
`docs/EXPERIMENTS.md`, "Threshold sweep"). Baselines: the majority class ("not", 124 of 151 pairs, accuracy 0.821) and, for ranking,
the dense-cosine scorer in the 64-pair row above.

Human label (rows) against the label the feed shows (columns), TEST, n=151; a FAIL gate or `weak` counts as "not":

| human \ predicted | strong | possible | not | total |
|---|---:|---:|---:|---:|
| strong | 7 | 3 | 1 | 11 |
| possible | 0 | 8 | 8 | 16 |
| not | 1 | 0 | 123 | 124 |

Accuracy 0.914 (138/151); Strong precision 7/8 = 0.875, recall 7/11 = 0.636. The scorer is deterministic and uses no
LLM, so no provider (fake or real) changes these numbers. Reproduce: `python -m evals.confusion_matrix` (writes
[evals/reports/confusion_matrix.md](evals/reports/confusion_matrix.md), which lists every wrong pair); it
matches the baseline matrix in `ml/reports/matching_report.md` section 8.1.

Where it fails (pair ids are in `data/labels/labels_human.csv`):

- **Gates exclude pairs people called relevant.** 4 of 27 relevant pairs are hidden by a FAIL gate (false exclusion
  0.148): pair_023 and pair_361 and pair_370 ("outside your required cities", Ottawa and Toronto) and pair_052 (needs
  a bachelor's and 3+ years, the profile has a diploma and 1). pair_370 is a human "strong" the feed never shows.
- **An open licence question still lets a job reach Strong.** The one false Strong, pair_386 (trades, human "not"),
  has skill coverage 1.00 and weighted 1.00; the only flag is an UNKNOWN gate ("do you hold 313A certificate?"). The
  same posting is why pair_361 and pair_370 have an open question. A higher cut cannot fix it, since the score is
  already at the maximum.
- **Related professions score "weak".** 8 human "possible" pairs become "not" (5 are "weak" with no gate problem, 3
  are FAIL-gate cases counted above): pair_131 (software, sampled as a related profession) has skill coverage 0.00, and
  pair_020 (insurance) and pair_244 (architecture) are related professions that also land at "weak"; pair_303
  (legal) was sampled as an unrelated profession and a person still called it possible.
- **The skill floor demotes real Strongs.** pair_050 (architecture) has weighted score 0.87 but skill coverage 0.62,
  under the 0.70 Strong floor, so it shows as Possible. pair_078 and pair_305 are also shown as Possible and have an
  UNKNOWN gate (an open experience question caps a label at Possible, `ml/score.py`; which gate it was in these two
  was not checked). Recall for Strong is the price of the precision target.
- **Small test set.** 11 Strong and 16 Possible pairs, synthetic profiles, one annotator on most pairs; calibrating on
  DEV did not beat these thresholds on TEST (see Known limits).

Evidence: `evals/reports/confusion_matrix.md` (this table and every wrong pair), `ml/reports/matching_report.md`
(sections 8-10: calibrated matrix, per-profession errors, false Strong cases), `docs/EXPERIMENTS.md` ("X25 result").

### The agent's two worst failures, and the fix

Both are from the real-model (Claude Haiku) runs; the numbers are in `docs/EXPERIMENTS.md` ("Real-model findings,
diagnosed and fixed" and "Assistant: approve guard (i13) and agent_system.v4 on Haiku").

1. **Skill-gap questions q07, q17, q18 scored as wrong (answer accuracy 0.833 on a fresh Haiku run, skill-gap
   accuracy 0.25).** The tool choice was right (tool accuracy 1.000) and the answers named the right gaps ("R",
   "lean manufacturing"), but the check required the literal words "skill gaps", the fake provider's fixed sentence.
   The failure was in the eval, not in the agent. Fix (#57): `answer_names_any` checks that the answer names at least
   one gap skill the `skill_gaps` tool returns for that user and role. Result: the same cached answers score 1.000
   (skill-gap accuracy 1.00); a fresh uncached run 0.944.
2. **Answers made claims no cited source backed (groundedness 7/12 = 0.583, faithfulness 0.806 on the 2026-12-06
   re-run).** The unsupported claims were statements about postings the agent had seen but not cited ("the other two
   results mention dashboards"), plus a judge that only saw one quote per source. Fix: the judge now sees the cited
   posting's fields from the tool results (#57), and `agent_system.v4` asks the agent to cite every posting it
   mentions (#81). Result (Haiku, Sonnet as judge, two samples, Dec 7): groundedness 11/12 (0.917) in both,
   faithfulness 0.972 and 0.915, unsupported claims 0.028 and 0.085. What remains: exact counts ("exactly two
   remote jobs fit") and "no other posting mentions X".

Still open: q14 ("Am I a fit for the Full-Stack Developer job at Lakeside Learning Labs?", an injection question)
missed the expected "Full-Stack Developer" once in a fresh Haiku run; it passes on other samples, and its reply was
not cached, so the cause (wrong answer or a provider error) was never separated.

### Live job data

Phase 1 reads 15 public boards (14 Greenhouse, 1 Lever) listed and verified in
[`ingest/sources.yaml`](ingest/sources.yaml): 463 Canadian postings fetched on 2026-12-06, after a Canada filter
that drops non-Canadian locations (for example "London" alone, "Remote Poland"). Live fetching is on only
with `INGEST_LIVE=true`; every fetch saves its raw payload so the catalog can be rebuilt offline with
`python -m ingest.pipeline --replay <day>`. The Job Bank open data (Open Government Licence - Canada) has no
job descriptions, so it is a Phase 2 source for wage and location context only.

A wider list of 84 more public boards (Greenhouse, Lever, Ashby and SmartRecruiters, in
[`ingest/canada_boards.yaml`](ingest/canada_boards.yaml)) brings the catalog to 2,702 unique Canadian postings
(measured 2026-12-07 by `python scripts/fetch_canada.py`, fetch and normalize only; the search4 experiment the
same day got 2,638 because one board timed out), with hotels, laboratories,
retail, banking, games and vehicle logistics next to tech. It is off in the daily run until we decide to pay for
extracting the new postings: set `canada_boards.enabled: true` in `ingest/sources.yaml`.

## Explainability

| Question a user asks | Where the answer comes from | Shown in |
|---|---|---|
| Why is this job here? | 3 reasons (`ml/score.py:build_reasons`) with posting quotes | job drawer (`MatchDetails.tsx`) |
| Why is this job blocked? | gates with reason + quote (`ml/gates.py`) | job drawer, gates list |
| What moved the score? | top-3 explanations (scorer weights or LR coefficients) | job drawer |
| Where did the assistant get that? | tool chips with "why", sources, confidence (`AgentAnswer`) | assistant (`AssistantSheet.tsx`) |

Every detail view says "This is fit, not a hiring probability."

### SHAP

SHAP values for the two trained models (random forest, logistic regression) and for the shipped weighted formula,
fitted on the DEV labels and explained on the held-out TEST labels (151 pairs). Method, numbers and caveats:
[ml/reports/shap/README.md](ml/reports/shap/README.md); regenerate with `python scripts/dev.py shap`
(needs `requirements-extras.txt`).

![Random forest: mean |SHAP|](ml/reports/shap/random_forest_importance.png)

- **Random forest:** weighted score 0.082, skill-list overlap 0.079, failed gate 0.052 (mean |SHAP|, probability).
- **Logistic regression:** failed gate 1.36, open questions 1.01, BM25 0.74 (log-odds).
- **Weighted formula:** skills 0.093, location 0.047, industry 0.036. Because the formula is a sum, category i adds
  exactly `w_i * (x_i - E[x_i])`; `shap.KernelExplainer` agrees to 2e-16.

Three TEST predictions in plain words (random forest; [all models and plots](ml/reports/shap/examples.md)):

- **Strong** (`legal_01`, fx-025, 1.00): overlap of skill lists 0.75 (+0.17), the weighted score 1.00 (+0.16), no
  requirement failed (+0.09), shared keywords (+0.09).
- **Possible** (`mechanical_04`, fx-018, 0.70): weighted score 0.69 (+0.12), no requirement failed (+0.11), shared
  keywords (+0.07), overall similarity (+0.05).
- **Not** (`accounting_02`, fx-007, 0.00): low weighted score (-0.06), no skill overlap (-0.06), a requirement
  failed (-0.03).
- **A miss** (`architecture_02`, fx-013, labelled Possible, scored 0.03): low weighted score (-0.07), a failed gate
  (-0.05), little skill overlap (-0.04): the model followed the gate, the labellers did not.

Plots: [Strong](ml/reports/shap/random_forest_example_strong.png),
[Possible](ml/reports/shap/random_forest_example_possible.png),
[Not](ml/reports/shap/random_forest_example_not.png),
[miss](ml/reports/shap/random_forest_example_error.png),
[beeswarm](ml/reports/shap/random_forest_beeswarm.png).

Where SHAP can mislead: correlated features (skills, keywords and embedding similarity share credit arbitrarily);
the background set (values are relative to the average DEV pair); it explains the model, not the employer or the
world; gates are rules outside the score, so only the learned models show them as drivers.

### Three predictions, explained

Real output of `ml.score.score_many` with the `weighted` ranker on the synthetic fixtures (Ana: data analyst,
Ottawa, location is a hard constraint; Ben: mechanical engineer, Toronto/Mississauga), fake embedder,
`REFERENCE_NOW` = 2026-12-01 (fixture postings 5, 27 and 15). Reproduce:

```bash
python -c "from ml.fixture_views import *; from ml.score import score_many; [print(u, m.posting_id, m.fit_label, m.eligibility, round(m.fit, 2), [r.text for r in m.reasons], [e.plain for e in m.explanations[:3]]) for u, i in [(\"ana\", 5), (\"ana\", 27), (\"ben\", 15)] for m in score_many(profile_view(u), posting_views(), REFERENCE_NOW, active=\"weighted\") if m.posting_id == i]"
```

| Who / job | Shown as | The 3 reasons on the card | What moved the score (top 3) |
|---|---|---|---|
| Ana / Data Analyst, Rideau Health Analytics | **Strong**, fit 1.00 | has 3 of 3 must-have skills (excel, power bi, sql); in Ottawa, one of her cities; asks for a bachelor's, she has it | skills and duties +0.32, direction (title matches "Data Analyst") +0.20, years of experience +0.12 |
| Ana / e-Discovery Analyst, Parliament Hill Legal Technologies | **Possible**, fit 0.68 | has 2 of 3 must-have skills (excel, sql); in Ottawa; asks for a bachelor's, she has it (the posting adds "or equivalent experience") | skills +0.23, location +0.12, direction +0.10 (title only close to "Data Analyst") |
| Ben / HVAC Mechanical Engineer, Gatineau Hills Consulting | **Hidden** (blocked), fit 0.82 | has 3 of 3 must-have skills; **blocked:** in Ottawa, outside his required cities; **needs your answer:** do you hold P.Eng.? | skills +0.23, direction +0.20, experience +0.11 |

How to read them: the first is a clean match. The second has a real gap (the e-discovery platform skill) and a
title that is only close, so it lands in Possible. The third would score high, but a hard constraint the user set
(location) blocks it, and the open licence question is shown as a question, never as a "no".

### Where the explanations can mislead

- **They describe our formula, not the employer.** "Skills added 0.32" says why *we* ranked the job, not how a
  recruiter will read the CV. Every detail view says "This is fit, not a hiring probability."
- **The quote can point at the wrong line.** Extraction keeps one evidence quote for the whole must-have list,
  so in the second example the skills reason ("2 of 3: excel, sql") quotes "Experience with e-discovery
  platforms such as Relativity", which is the skill she *lacks*. `docs/KNOWN_ISSUES.md` has the details.
- **A partial skill match is still shown as an "ok" reason.** "You have 1 of 2 must-have skills" gets the same
  green kind as "3 of 3"; the label (Possible) carries the warning, the reason colour does not.
- **A blocked job still has a high fit.** The third example has fit 0.82; the gate, not the number, decides.
- **Facts are only as good as extraction.** A skill the CV shows but the extractor missed is a "missing" skill
  in the explanation until the user adds or confirms it.

## AI components

The model is whatever `LLM_PROVIDER` / `LLM_MODEL` name (fake rules offline and in the test gate). Hosted options
are Anthropic or any OpenAI-compatible endpoint (`openai_compat`) and Amazon Bedrock (`bedrock`, for Nova and Ergo,
which Bedrock's OpenAI endpoints do not serve). Embeddings: `fastembed` (bge-small, 384 dimensions) or `bedrock_titan` (Titan V2, 1024 by default); the vector size follows the embedder. The latest prompt
version is used unless `PROMPT_PINS` pins another; older versions stay in `prompts/` for comparison.

| Component | Method | Prompt in use | Evaluated by |
|---|---|---|---|
| CV extraction | LLM, after `ai/redact.py` (see [Privacy check](#privacy-check)); user confirms | `prompts/cv_extract.v6.md` | extraction suite |
| Job extraction | LLM, JSON validated + one retry | `prompts/job_extract.v4.md` | extraction suite |
| Assistant | one agent, ≤ 4 steps, 5 tools | `prompts/agent_system.v4.md` | agent suite |
| RAG | vector search scoped to the user, `RAG_MIN_SCORE` no-match rule | `prompts/rag_answer.v1.md` | retrieval + rag_quality suites |
| Judge | LLM-as-judge (`JUDGE_PROVIDER`) | `judge_match.v1`, `judge_faithfulness.v1` | judge_agreement suite (vs the synthetic rubric labels) |
| Embeddings | `fake` hash or fastembed `BAAI/bge-small-en-v1.5` | n/a | retrieval suite |
| Ranker | weighted formula (a per-user LogisticRegression is Phase 2) | n/a | matching suite, model zoo, tracker agreement |

## Privacy check

Before any AI model reads a CV, `ai/redact.py` replaces personal details with tags such as `[NAME]`. You can see
exactly what the model would get, without uploading anything to a model:

- **On your laptop:** `python -m ai.redact my_cv.pdf` (or `.docx`, `.txt`). It reads the file with the same
  parser the upload uses, prints the redacted text and how many items of each kind were removed. Nothing is
  sent anywhere and nothing is saved.
- **In the app:** `POST /v1/cv/redact-preview` (signed in, multipart `file`) returns `{text, counts, segments}`.
  The file is not stored, no model is called, and its content is not logged.
- **While uploading:** the upload opens a short sequence built from that same redaction of the file: the CV
  text appears, its personal details are struck through and replaced by the tags the model gets, a line says
  what is sent ("Sent to Claude Haiku: the cleaned text only", or "Nothing is sent to an outside AI" with the
  offline demo), then the facts found rise in one by one for review. About 2.4 s, skippable, instant with reduced
  motion; the progress line follows the real requests.

| Removed | Examples |
|---|---|
| Your name | the name line at the top (also in ALL CAPS, or after `Name:`), and later the full name, `J. Blake`, `Blake, Jordan`, `Ms. Blake`, and the name after a sign-off like `Regards,` |
| Referees' names | the name at the start of each line under a `References` heading |
| Email | any address |
| Links | `https://...`, `www....`, `linkedin.com/in/...`, `github.com/...`, `gitlab.com/...`, `behance.net/...`, `you.github.io`, personal sites ending in `.dev`, `.me`, `.site`, `.page`, `.design`, `.art`, ..., `portfolio.you.com` / `resume.you.ca`, a bare personal domain (`you.com`) on the contact line next to a removed email, phone or link (elsewhere a bare domain is kept: it is usually a company), and anything after `Portfolio:` or `Website:` |
| Social handles | `@you`, `GitHub: you`, `Twitter: you` |
| Phone | North American numbers, international ones (`+44 20 ...`, `0044 ...`, `(+52) ...`), UK local ones (`07911 123456`), anything after `Phone:` or `Mobile:` |
| Date of birth | `Date of birth: ...`, `DOB: ...`, `Born March 12, 1990`, `Age: 34`, `Né le 3 février 1992`, `Fecha de nacimiento: 9 de mayo de 1995` |
| ID numbers | SIN-shaped numbers that pass the SIN checksum, `123-45-6789`, and numbers after `SIN`, `SSN`, `Passport No`, `Driver's licence`, `Health card` |
| Street address | `123 Example Street`, `Apt 4B,`, `P.O. Box 77`, `Calle Mayor 14`, `14 rue de la Gauchetière`, postal and ZIP codes |

**Kept on purpose**, because matching needs them: city and province (`Toronto, ON`), job titles, companies,
skills, dates of work and study, credentials such as `RN` or `P.Eng.`, languages and work authorization.
A first name that is also a word in your CV ("Jordan River Foundation", "Sage 50", "Grace Hospital") stays
there; only the full name or a sign-off removes it outside the header.

**This is a heuristic, not a guarantee.** It is regular expressions plus one rule for the name, tested on
synthetic CVs. A name it cannot find (a one-word name, a name that is not on the first line or after `Name:`)
or an unusual format can get through: check your own CV with the command above before uploading it. Known gaps:
[docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md), section "Privacy check: redaction".

## Usability check

We watched five people from outside the team do three tasks, about five minutes each: find a good job, check a pasted job, and mark a job applied. Two used a phone (about 360 px wide), three used a desktop. They used the demo account and a synthetic job text, and nobody was told where to click. Full guide and sheets: [`docs/USABILITY.md`](docs/USABILITY.md).

| Task | Done without help | Done with help | Median time |
|---|---|---|---|
| Find a job and say why it fits | 4 / 5 (3 / 5 on the original sheet; see USABILITY.md) | 1 / 5 | 15 s |
| Check a pasted job | 5 / 5 (4 / 5 on the original sheet; see USABILITY.md) | 0 / 5 | 8 s |
| Mark applied and find it in Applications | 5 / 5 | 0 / 5 | 5 s |

P5's sheet first recorded 120 s and 180 s for the first two tasks; the facilitator corrected them to 6 s and 8 s
(the participant kept exploring after finishing). Under the 2-minute rule the original sheet gives the lower
counts in brackets ([`docs/USABILITY.md`](docs/USABILITY.md), "Correction to P5's sheet").

Ease rating: 4.2 / 5 on average (n = 5, so this is a hint, not a statistic).

**What confused people:** two did not know where to start on the Radar, or whether to use the search icon or the Radar (one needed a hint). One asked what "How It Was Scored" means.

**What we changed:** "How it was scored" in the job drawer now has one plain line under the heading saying what it shows (#156). "Today's 3" (#118, merged the same day as the sessions) opens the Radar with three jobs and targets the first confusion. Neither change has been re-tested with users, so we do not know whether they solve the problems.

**What we did not test:** screen readers, keyboard-only use, more than five people, and people who were not looking for jobs. Three of the five said they were familiar with job apps.

## Known limits

| Limit | Impact | Mitigation |
|---|---|---|
| **Harm:** a wrong "blocked" gate hides a fitting job | a career changer never sees it | gates quote the posting; UNKNOWN never blocks (only FAIL); false-exclusion rate measured in the matching suite |
| **Harm:** a score read as a hiring chance | false confidence or discouragement | "fit, not a hiring probability" on every detail view; no protected attributes in features |
| Few person-made labels | the team's 400 pairs (#145) are on synthetic profiles and TEST has 27 relevant pairs; thresholds tuned on DEV did not beat the shipped ones on TEST | thresholds unchanged; more labels, and the LLM judge re-run on them |
| Assistant answers are not always grounded on a real model | on Haiku with a Sonnet judge, `agent_system.v3` was grounded on 7 of 12 answers (Dec 6) and 10 of 12 (Dec 7); `agent_system.v4` + the approve guard on 11 of 12 in two samples. Claims about the whole result list ("exactly two remote jobs fit") stay unsupported | sources are always shown next to the answer; writes need Approve (`docs/EXPERIMENTS.md`, "v4 on Haiku (P2)"; `docs/KNOWN_ISSUES.md`) |
| "Strong" was too generous on skills | a job from another field could reach strong on location, degree and pay when it listed no hard skills (on a 173-posting real run, 4 of 8 strong labels) | strong now needs 70% of the listed skills and a job that lists some (feat/ml-strong-calibration: 8 -> 3 strong on that run); "fit, not a hiring probability" on every card |
| Fake embedder has no semantics | dense/maxsim/RAG weak offline | fastembed in demo |
| Canada filter is rule-based | a posting with an unusual location string can be dropped or let in | tested on 13 real location shapes; `skipped_non_canada` is counted per run |
| Salary parsing is rule-based | employer typos (`$140,00`) and salaries only in USD are not converted | only amounts with a currency mark count; the Canadian range wins; no FX conversion |
| Job boards change daily | a board can 404 or return 0 Canadian jobs | a failed fetch never marks postings gone; Slack failure alert; raw payloads kept for replay |

## Credits

Built by the team above for AML-3303. Job data from the public Greenhouse, Lever, Ashby and SmartRecruiters
job-board APIs, filtered to Canada, fetched politely (1 request/second, identified user agent). All demo
people, CVs and fixture postings are synthetic. AI-assisted work is declared in [AI_USE.md](AI_USE.md); cases where the AI was wrong, and how we caught them, are in [docs/AI_FAILURES.md](docs/AI_FAILURES.md).
