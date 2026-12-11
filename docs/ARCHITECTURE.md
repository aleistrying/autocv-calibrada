# Architecture

One Python process (FastAPI) holds all domain code; the React app talks to it over `/v1`. The
same code runs on a laptop (SQLite, fake providers) and on the server (PostgreSQL + pgvector,
real providers) — only `.env` changes. Free hosts that give one container run `infra/single_app.py`, where the
API also serves the React build (no Caddy). The Phase 3 AWS target is in [CLOUD_PLAN.md](CLOUD_PLAN.md).

```
browser ──> Caddy ──> web (static React build)
               └────> api (FastAPI) ──> PostgreSQL + pgvector  (or SQLite without Docker)
                        ├─ ai/      LLM provider (fake | ollama | openai_compat | bedrock | cli), embeddings, agent, RAG
                        ├─ ml/      gates, scorers, weighted formula (a learned model is Phase 2)
                        └─ ingest/  sources -> normalize -> dedupe -> extract -> embed -> lifecycle (APScheduler)
```

**Why Postgres + pgvector, not ChromaDB.** One database holds the structured rows (users, facts, postings,
matches) and their embeddings (384 or 1024 dims, tagged with the model), so retrieval joins postings and filters by scope and owner in one SQL
query (`ai/rag.py:vector_search`). There is no second store to keep in sync when a posting changes or is deleted
(`ON DELETE CASCADE` removes its vectors too). ChromaDB would add a separate service for the same
nearest-neighbour search, which at our scale (hundreds to a few thousand chunks) takes milliseconds in Postgres.

## Component diagram

The daily workflow alone is in the [README](../README.md#how-it-works). Interactive version with owners and
files per box: [`diagram/index.html`](diagram/index.html) (tabs: information flow, states, EC2 demo, local stack + CI,
models and where they run, modules). It is generated, never edited by hand: `architecture/graph.json` is the code's
structure from static analysis (`archgraph scan --code`, with `architecture/code.json` holding import cycles, layer
checks and dead-code candidates), `architecture/views.json` is the curated picture, and `build.py` turns it into the
page.

```mermaid
flowchart TB
  U(["👤 User"]) <--> FE["Frontend · React<br/>Radar · Check a job · Applications · Profile · Ask · Lab (dev mode)"]
  FE <-->|"REST /v1 + JWT"| API["Backend API · FastAPI<br/>guardrails · auth · validation · business rules · /health"]
  API <--> DB[("PostgreSQL + pgvector<br/>users · facts · postings · chunks · matches<br/>applications · agent_runs · llm_calls · eval_runs")]
  API --- FS[("File store<br/>raw CVs")]

  subgraph ING["① Daily ingest · scheduled job"]
    direction LR
    QRY["per-user queries<br/>target titles + accepted roles"] -.->|filter| NRM
    SRC["Greenhouse · Lever · Ashby<br/>SmartRecruiters · fixtures"] --> NRM["normalize · dedupe<br/>gone after 2 misses"]
    NRM --> JX{{"LLM: job_extract<br/>must / nice skills, education, licences"}}
    JX --> EMB["chunk + embed<br/>bge-small or Titan V2<br/>embedding_cache table"]
  end
  EMB --> DB

  subgraph PRO["② Profile"]
    direction LR
    CVU["CV upload<br/>(first onboarding step)"] --> RED["redact PII"] --> CX{{"LLM: cv_extract"}} --> OK1[/"✋ user confirms facts"/]
    OK1 --> ONB[/"preferences onboarding<br/>prefilled: /v1/preferences/suggest"/]
    OK1 --> ROL[/"roles you might also fit<br/>role taxonomy · optional LLM"/]
  end
  FE --> CVU
  OK1 --> DB
  ONB --> DB
  ROL --> DB

  subgraph MAT["③ Matching · the core"]
    direction LR
    G["hard gates<br/>PASS · FAIL · UNKNOWN"] --> SC["scorers: skill coverage · BM25 · TF-IDF<br/>dense cosine · maxsim · hybrid RRF · weighted"]
    SC --> LR2["Phase 1 ranker: weighted formula<br/>skills 40 · exp 15 · location 15<br/>edu 10 · domain 10 · prefs 10 + thresholds<br/>blended with direction fit (target titles, level)"]
    LR2 --> FEED["capped feed · 3 reasons each<br/>never padded"]
    LR2 -.->|"opt-in, beta"| RR{{"LLM: rerank_judge<br/>re-orders the top 50 shown<br/>never hides or relabels"}} -.-> FEED
  end
  DB --> G
  FEED --> FE
  FEED --> SLK["Slack daily digest"]
  PASTE["Check a job: text · Markdown · link · file<br/>(services/intake.py)"] --> JX2{{"LLM: job_extract"}} --> G

  subgraph AG["④ Assistant · one agent, max 4 steps"]
    direction LR
    Q["question"] --> A{{"LLM: agent_system<br/>picks a tool + says why"}}
    A --> T1[["tool: search_jobs · SQL"]]
    A --> T2[["tool: explain_match · ML"]]
    A --> T3[["tool: search_postings · RAG"]]
    A --> T4[["tool: skill_gaps · SQL"]]
    A --> T5[["tool: update_application · write"]]
    T5 --> OK2[/"✋ user clicks Approve"/]
    A --> ANS["answer + tool used + why + sources<br/>or 'no match'"]
  end
  FE --> Q
  ANS --> FE
  OK2 --> DB

  subgraph TR["⑤ Training and evaluation"]
    direction LR
    LAB1["rubric labels (synthetic)<br/>profile × job pairs"] --> SPL["split by posting<br/>train / val / test"]
    SPL --> TRN["pick thresholds on validation<br/>model zoo compares trained models"]
    TRN -.->|"Phase 2: per-user weights"| LR2
    EVS["eval suites: matching · retrieval · extraction<br/>agent · RAG faithfulness · judge agreement<br/>+ human agreement · model zoo"] --> JD{{"LLM-as-judge"}}
    EVS --> HIST[("eval history<br/>runs.jsonl · eval_runs · MLflow")]
  end
  HIST --> FE
```

**Shapes:** hexagons are **LLM** steps · double-edged boxes are the agent's **tools** · ✋ slanted boxes are where
the **user confirms or approves** · cylinders are storage. ③ is the ranking model; ④ is the agent with RAG.
The Phase 1 ranker is the `weighted` formula (`ACTIVE_SCORER=weighted`, the default). `python scripts/dev.py train`
can still fit the logistic-regression `learned` scorer and `ACTIVE_SCORER=auto` would use it, but per-user
learned weights are Phase 2; the model zoo (#44) found no trained model that ranks better on today's labels.

## Module map

| Package | Files | Responsibility |
|---|---|---|
| `backend/app` | `main.py` | app factory, CORS, error handlers, `ROUTERS` list, scheduler start |
| | `config.py` | every setting (`Settings`), read from env / `.env`; `DEV_MODE` gates the Lab and the debug fields in responses |
| | `db.py` | engine, sessions, `EmbeddingVector` (pgvector or JSON), `UTCDateTime` |
| | `models.py`, `alembic/` | tables (CONTRACTS §3) and migrations |
| | `schemas.py` | request/response models (CONTRACTS §5) |
| | `auth.py` | JWT, `current_user`, Google ID-token check, email + password (scrypt), demo users |
| | `errors.py` | `AppError` -> `{code, message, trace_id}`, `X-Trace-Id` header, one `http.request` log line per request |
| | `ratelimit.py` | usage limits for the routes that call the LLM: per user and per address per hour, global per day, per-user quotas, `LLM_KILL_SWITCH`; in process memory, off when 0 |
| | `guardrails.py` | public-demo guardrails (#184): request size and per-address / per-user request rates on every route, sign-up caps, read-only modes; all off by default, demo values in `infra/deploy/demo.env.example` |
| | `shared.py`, `netsafe.py` | standard-library helpers several packages use (`read_jsonl`, `as_utc`); SSRF address rules for outbound links |
| | `observability.py` | the one logging function `log_event` (+ `timed`, `log_exception`, `log_http`): JSON Lines to stdout and `var/logs/app.jsonl`, trace id and user id from the request context, `safe_fields` redaction guard, `add_sink` for future destinations (docs/OBSERVABILITY.md) |
| | `routers/*.py` | thin HTTP layer: parse, call a service, return a schema |
| | `services/jobs.py` | ProfileView/PostingView builders, match cache, feed, private analyses |
| | `services/profile.py` | preferences, facts, CV upload -> text -> redaction -> extraction |
| | `services/fact_dates.py`, `services/fact_order.py` | fact dates read from the evidence quote; the Profile's fact order |
| | `services/preferences_suggest.py` | prefilled onboarding answers from saved prefs, facts and the catalog |
| | `services/roles.py` | "Roles you might also fit": `suggested_titles` per user (taxonomy top-up, LLM refresh, accept / dismiss) |
| | `services/intake.py` | Check a job's smart input: text/Markdown/link/file -> posting text + guessed title and company; link fetch from allowlisted job boards only, with the SSRF guard and a pinned address |
| | `services/applications.py` | tracker with transition rules + event log |
| | `services/rerank.py` | AI re-rank (beta, opt-in): server switch, usage limit, `rerank_cache`, applies the AI order to the feed |
| | `services/documents.py` | PDF and DOCX -> raw text, shared by the CV upload and Check a job's file intake |
| | `services/demo_data.py` | Ana/Ben + fixture catalog seeding, sample CV rendering |
| `ingest` | `contracts.py` | `RawPosting`, `SourceAdapter`, `Requirements`, `NormalizedPosting` |
| | `sources/{fixture,greenhouse,lever,ashby,smartrecruiters}.py`, `sources/http.py` | adapters; polite HTTP (1 req/s, 10 s, UA) |
| | `sources/base.py`, `sources/archive.py`, `sources/local_file.py` | what every board adapter shares (injectable `get_json`, raw-payload hook, Canada filter, health check); raw payload archive and `--replay`; your own postings from a JSONL file outside the repo (`LOCAL_POSTINGS_JSONL`) |
| | `sources.yaml`, `canada_boards.yaml` | the daily catalog's boards; the wider Canadian board list (off until `canada_boards.enabled`) |
| | `discovery/` (experiment, CLI only: `python -m ingest.discovery.run`) | company discovery: employers for a role + area (local Ollama model, DuckDuckGo HTML search, catalog) -> ATS probes and careers pages -> JSON-LD / adapter postings; search-and-click page classifier; `net.Web` = https, robots.txt, 1 req/s per host, SSRF check + pinned IP, stop on 429 and on bot checks. `--headless`: `headless.py` renders JavaScript-only careers pages in headless Chromium (Playwright extra) as a fallback, the browser offline behind a dead proxy and every request it makes fetched through `net.Web`; Workday / Oracle Recruiting read through their public job-list endpoints. Not imported by the app; raw data outside the repo |
| | `diverse.py` (+ `scripts/fetch_diverse.py`), `diverse_boards.yaml` | cross-profession posting dataset for the crossdomain eval; output stays outside the repo |
| | `canada.py` (+ `scripts/fetch_canada.py`) | catalog size by board, province, city, work mode and profession group; fetch and normalize only, no DB, no LLM |
| | `normalize.py`, `dedupe.py`, `lifecycle.py` | HTML->text, location/mode/salary; content-hash dedupe + reposts; 2 misses -> gone |
| | `pipeline.py`, `scheduler.py`, `alerts/slack.py` | orchestration + CLI; daily job; digest |
| | `queries.py` | per-user query plan for the daily run: all users' titles + accepted suggested roles x places, deduped, capped round-robin; title + place filter |
| `ml` | `contracts.py` | `Gate`, `MatchResult`, `ProfileView`, `PostingView`, `Scorer` |
| | `gates.py` | PASS / FAIL / UNKNOWN per requirement |
| | `scorers.py` | skill_coverage, jaccard, tfidf_cosine, bm25, dense_cosine, maxsim, hybrid_rrf, weighted; graded preferences (title similarity, salary curve) |
| | `direction.py` | direction fit (#39): target titles + the level they name; blended into the weighted fit by `fit_focus`, and the two "can't be Strong" caps |
| | `features.py`, `train.py` | the 13 learned-scorer features; LogisticRegression training -> `artifacts/learned_v1.joblib` (Phase 2 path, off by default) |
| | `score.py` | runs gates + all scorers, picks the active one, labels, reasons, explanations |
| | `gaps.py`, `taxonomy.py`, `fixture_views.py` | skill gaps; alias -> canonical skills; DB-free views for evals |
| | `qualifications.py`, `labels.py` | education levels, licence matching, language names; the one labels-CSV reader (utf-8-sig, trimmed) |
| `ai` | `contracts.py` | `LLMRequest/Response`, `AgentAnswer`, `TOOLS`, `NO_MATCH_TEXT` |
| | `llm.py`, `fake_llm.py`, `prompts.py` | providers (fake, native Ollama `/api/chat` with `num_ctx`, `openai_compat`, `bedrock` via boto3 Converse, `cli`) + cache + JSON validation/retry + logging; deterministic fake; prompt loader |
| | `redact.py`, `extract.py` | PII removal; CV facts and job requirements |
| | `embeddings.py`, `embedding_cache.py`, `rag.py` | fake / fastembed / Bedrock Titan V2; the `embedding_cache` table (model + size + text hash, no text); chunking, scoped vector search (exact scan) |
| | `tools.py`, `agent.py`, `judge.py` | five tools; the tool loop + approve; LLM-as-judge |
| | `rerank.py` | AI re-rank judge: redacted profile summary, posting input, quote check, `ai_order` |
| `evals` | `contracts.py`, `history.py`, `run.py`, `report.py`, `suites/`, `sandbox.py`, `datasets/`, `metrics.py` | suites -> `EvalRun` -> `history/runs.jsonl` + `eval_runs` (+ MLflow) |
| | `experiments.py`, `experiments.yaml`, `x19_cache.py` | baseline vs candidates (`dev.py exp`); the cache experiment |
| | `agreement.py`, `model_zoo.py` | fit vs a person's own ratings (`dev.py agree`); weighted vs trained models (`dev.py zoo`) |
| | `calibrate_human.py`, `analyze_human.py`, `plot_human_results.py`, `report_figures.py` | human-label evaluation (#145): DEV-only threshold calibration, TEST diagnostics, its figures; the final report's two result figures |
| | `train_human.py`, `rules_labels.py` | experiment X25 (`dev.py x25`): a learned scorer on the human DEV labels, plus rule-made training pairs (never a model, never a TEST posting) |
| | `tracking.py`, `mlflow_backfill.py` | MLflow logging for every eval command; import old `runs.jsonl` (`dev.py backfill`) |
| `frontend/src` | `api/`, `design/tokens.ts`, `components/`, `pages/`, `lib/` | typed client, tokens, UI, small browser helpers |
| | `lib/useSingleFlight.ts` | runs an async action once at a time, so a fast double click sends one request |
| | `pages/onboarding/` | first-run wizard (/welcome): CV step first (upload, confirm facts), then preferences; the gate opens it once for real users |
| | `pages/profile/` | fact kinds and icons, date parsing/formatting, the custom kind picker |
| `infra` | `docker-compose.yml`, `Dockerfile.*`, `Caddyfile*`, `deploy/` | containers, proxy (also serves the deck at `/slides`), runbook |
| | `deploy/demo_day.sh` (+ `scripts/db_snapshot.py`) | EC2 demo: one t3.small in ca-central-1, Bedrock-only IAM instance role, Elastic IP + sslip.io, Caddy HTTPS; `reserve-ip`, `ship-db` restores a laptop-built database snapshot |

## Where shared code lives

Before writing a helper, look here: if the concern has a home, import from it; if it doesn't, add it to the
row's module (or add a row in the same PR). One implementation per concern.

| Concern | Module (import from here) | Notes |
|---|---|---|
| Settings, env vars, `REPO_ROOT` | `backend/app/config.py` | never read `os.environ` elsewhere (`scripts/dev.py` is the exception: it runs before the venv) |
| JSON Lines files, naive datetime -> UTC, dataset/file hash | `backend/app/shared.py` (`read_jsonl`, `as_utc`, `file_hash`) | standard library only; no settings, DB or network. `evals.history.dataset_hash` = `file_hash` (16 chars) |
| Outbound fetch of a user/model link: public-IP check, IPv4 pick, pinned URL, DNS | `backend/app/netsafe.py` | used by Check a job's link intake and company discovery |
| Polite job-board HTTP (1 req/s, timeout, UA) | `ingest/sources/http.py` | ingest adapters only |
| Job-board adapter boilerplate: injectable `get_json`, payload hook, Canada filter + skip count, health | `ingest/sources/base.py` (`AtsSource`) | a new ATS adapter extends it and writes only its URL and mapping |
| PDF / DOCX -> raw text | `backend/app/services/documents.py` (`read_pdf`, `read_docx_lines`) | callers (CV upload, Check a job) keep their own limits wording and clean-up |
| Which postings a user may see (public, or private and theirs; active only by default) | `ai/rag.py` (`visible_clause`) | `services/jobs.visible_postings` and RAG search both filter with it, in the query |
| A user's tracked jobs, one application | `services/jobs.py` (`saved_posting_ids`), `services/applications.py` (`find_application`) | routers never write these queries |
| API errors `{code, message, trace_id}` | `backend/app/errors.py` (`AppError`) | |
| Signed-in user, admin access (`ADMIN_EMAILS`) | `backend/app/auth.py` (`current_user`, `is_admin`, `admin_user`, `user_out`); email lists via `config.py` (`Settings.admin_emails`, `is_admin_email`, `email_allowed`) | the one admin rule; routers never import another router (import-linter) |
| In-process request / guardrail counters (Monitoring) | `backend/app/metrics.py` (an `observability` sink); the snapshot in `services/monitoring.py` | counts log events, never adds instrumentation of its own; resets on restart |
| Logging / observability | `backend/app/observability.py` (`log_event`, `log_http`, `timed`, `log_exception`) | never log CV text or prompts |
| Database session, `EmbeddingVector`, `UTCDateTime` | `backend/app/db.py` | |
| HTML -> text, location / province / work mode, salary, content hash | `ingest/normalize.py` | intake and discovery still have their own HTML parsers (KNOWN_ISSUES) |
| Skill aliases -> canonical skill | `ml/taxonomy.py` | |
| Title words, "posting title matches a target title", adjacent roles | `ml/roles.py` (`title_matches`, `title_key`, `covered`, `suggest_roles`) | `services/preferences_suggest.title_matches` is the same function, re-imported |
| Degree ranks, licences | `ml/qualifications.py` | |
| Hourly pay -> yearly | `ml/scorers.py` (`per_year`, `HOURS_PER_YEAR`) | max vs midpoint is still per caller (KNOWN_ISSUES) |
| Fit labels, thresholds, skill floor | `ml/score.py` (`DEFAULT_THRESHOLDS`, `SKILL_FLOOR`) | evals import them, never copy the numbers |
| Fact dates from an evidence quote | `backend/app/services/fact_dates.py` | |
| PII redaction before any LLM call | `ai/redact.py` | |
| Prompt loading, LLM calls, JSON validation | `ai/prompts.py`, `ai/llm.py` | |
| Embeddings, cosine | `ai/embeddings.py` | |
| Embedding cache (table `embedding_cache`) | `ai/embedding_cache.py` (`embed_cached`) | every caller with a session |
| Eval metrics | `evals/metrics.py` | app code never imports `evals` |
| Features of labelled (user, posting) pairs for offline training | `evals/model_zoo.py` (`featurize`, `Pairs`) | model zoo and X25; `catalog=True` scores against every active posting |
| Rule-made training labels (`label_source="rules"`, never human) | `evals/rules_labels.py` | rubric rules and the formula's label; no LLM ever labels |
| Frontend: every API call | `frontend/src/api/client.ts` | ESLint blocks `fetch` anywhere else |
| Frontend: queries several screens share (key + cache policy) | `frontend/src/api/queries.ts` (`useAuthConfig`) | add `useProfile` etc. here, not a new `useQuery` per page |
| Frontend: dates, money, salary, percent, place line | `frontend/src/format.ts` (`formatDate`, `formatDateTime`, `formatShortDateTime`, `pct(x, digits)`, ...) | no `toLocaleString` / `toFixed` for display in a page |
| Frontend: colours, label/tone maps | `frontend/src/design/tokens.ts` + `index.css` variables | no hex colours in components |
| Frontend: icons | `frontend/src/components/Icon.tsx` | no inline `<svg>` elsewhere |
| Frontend: buttons, cards, `ErrorBox`, chips | `frontend/src/components/ui.tsx` | |
| Frontend: localStorage flags and JSON values | `frontend/src/lib/storage.ts` (`readFlag`, `writeFlag`, `readJson`, `writeJson`) | never call `localStorage` in a page: blocked storage throws |

**Layers** (checked by `python scripts/dev.py arch`, `pyproject.toml [tool.importlinter]` and
`frontend/eslint.config.js`): routers are imported only by `main.py`; app code never imports `evals`; `ml` has no
database, HTTP or services; `ai` and `ingest` don't import `backend.app.services` (5 listed exceptions,
KNOWN_ISSUES); the `contracts.py` files import no services or providers; on the frontend only `api/client.ts`
calls `fetch`, and components, the client, tokens and `lib/` never import a page.

**How to add a helper.** (1) Search the table and the code (`grep -rn "def <idea>"`) before writing one.
(2) Put it in the row's module; a new concern gets a row here in the same PR. (3) A helper used by two
packages goes as low as it can: `backend/app/shared.py` (standard library only) or the lowest package that
owns the concern, never in a router or a page. (4) Give it a docstring and a unit test. (5) Run
`python scripts/dev.py arch`: it fails on a layer violation or on any copied block of 5+ lines / 50+ tokens in
Python or TypeScript (jscpd, `.jscpd.json`: any clone fails, there is no percentage allowance). `python scripts/dev.py
test` runs both halves too (import-linter, and `tests/unit/test_architecture_guard.py` for jscpd, which skips when
`frontend/node_modules` is missing). `tests/` itself is not scanned yet (KNOWN_ISSUES). Fix a clone by moving the
code, not by raising the threshold.
The `architecture-reviewer` agent (`.claude/agents/architecture-reviewer.md`) checks a diff against this table.

## Request flows

**Feed** `GET /v1/jobs/feed` → `services.ranking` (a built feed is cached per user for 2 h, keyed on the profile,
preferences, visible postings, applications, accepted roles and filters; nothing is cached while a ranking job runs;
saves start one background ranking job per user, a newer job supersedes the running one) → `services.jobs.get_feed`
(a user with no confirmed fact gets an empty feed) → `rescore_user` (recomputes `matches`
only if the profile hash or catalog changed) → filter active postings (public ones, plus a catalogue loaded for this user only) → drop FAIL
(unless `include_blocked`) → keep only `strong`/`possible` → sort → cap at `feed_cap`.
`checked_count` counts every posting considered; the feed is never padded with weak jobs.
With `preferences.rank_mode="ai"`, `LLM_RERANK_ENABLED=true` and the fit sort, `services.rerank.apply` takes the
sorted shown jobs (after gates and labels), reads `rerank_cache` for the top `RERANK_TOP_N`, judges only the
uncached ones (`rerank_judge` prompt, one call per job, parallel on a real provider, one `LLM_RATE_LIMIT_*` request
per feed load) and re-orders them by score; a failed judgment keeps its rules slot. Then the cap. The jobs and
their labels are the same as in the rules order; each judged item carries its AI line (`ai_rerank`).
With `RERANK_SCOPE=wide` (experimental, off by default) the judge also sees on-target weak jobs (direction fit
>= `RERANK_WIDE_MIN_DIRECTION`, at most `RERANK_WIDE_CAP` jobs in all) and a weak job scored
`RERANK_WIDE_MIN_SCORE` or more joins the list with its weak label; FAIL jobs never do.

**Ingest** `ingest.pipeline.run_source(session, adapter)`: fetch → for each posting, inside a savepoint:
normalize → upsert (dedupe) → `job_extract` (skipped when a posting with the same content hash already has
requirements) → chunk + embed. A failing posting rolls back alone. If it failed on a timeout or a transient
provider error (connection error, HTTP 429/5xx; `ingest.pipeline.is_transient` follows the exception's cause
chain), it is retried once after all the others, with `LLM_RETRY_TIMEOUT_S` when that is set (0 = the normal
`LLM_TIMEOUT_S`). Permanent errors (invalid JSON after the LLM layer's own retry, validation, bad data) are not
retried. `ingest_runs.counts` adds `retried`, `recovered` and `retry_failed`; `errors` counts the postings not
stored. Logs carry posting ids and error types only. A posting that still fails is picked up by the next run.

**Per-user ingest** `ingest.scheduler.run_daily`: before the sources run, `ingest.queries.plan_for` builds one query
per (title, place) from every user's target titles and accepted suggested roles (dismissed ones never), deduped
across users and capped at `INGEST_MAX_QUERIES_PER_RUN`, round-robin so the cap never leaves a user out. The boards
have no search parameter and ask for light use, so each is still fetched once; with `INGEST_QUERY_FILTER=true`
a posting is stored only when its title has every word of a query title and its place fits (the user's city,
remote, or none stated). Skipped postings count as seen, so the lifecycle never marks them gone
(`counts.skipped_off_query`). Postings are stored once (the usual dedupe), every user is rescored, and the run
result reports, per user id, how many new postings matched that user's queries (counts only, never titles).
In the feed, a job whose title matches an accepted suggested role and none of the user's own titles carries
`matched_via {kind: "suggested_role", title}`.

**Scoring** `ml.score.score_many(profile, candidates)`: gates (`ml/gates.py`) → every scorer
(corpus scorers fitted on the candidate set) → active scorer (`ACTIVE_SCORER`, default `weighted`; `auto` picks
`learned` if its artifact exists) → label = thresholds + must-skill floor (Strong also needs 2 matched must-haves) → 3 reasons + 3 explanations.
With target titles, the weighted fit is `w x fit + (1 - w) x direction` (`ml/direction.py`, w = 0.8 / 0.6 / 0.4
for `fit_focus` skills / mix / direction) and a wrong-level or off-target job is capped below Strong.

**CV upload** `POST /v1/profile/cv` → validate type/size/empty/pages → store under
`FILE_STORE_DIR/<user>` → text (pypdf / python-docx) → `ai.redact` → `cv_extract` prompt →
unconfirmed facts. Only confirmed, unexpired facts reach matching.

**Check a job** `POST /v1/analyze` → posting with `scope=private, owner_user_id=me` → `job_extract`
→ chunks for the owner's RAG → score in the context of the user's catalog. Private postings never
appear in the feed or in anyone else's search: the scope filter is in the SQL query, before ranking.
The page itself uses `POST /v1/analyze/source`: one input that takes pasted text or Markdown, a link or a
file (PDF, DOCX, TXT, MD, HTML). `services/intake.py` reads it into plain text offline (pypdf,
python-docx, the standard library's `html.parser`, JSON-LD JobPosting when a page has one), guesses the
title and company, and hands it to the same `analyze_private`. A link is fetched only from the allowlisted
job boards (Greenhouse through its job API, Lever, Ashby, SmartRecruiters; docs/CONTRACTS.md), after the SSRF
guard (https, public addresses only, the checked address pinned for the request, every redirect re-checked,
timeout and size cap). Any other site, LinkedIn included, gets `url_not_supported`: paste the text or the
page's HTML instead.
`PATCH /v1/analyze/{id}` lets the owner fix the guessed title or company, and rescores.

**Assistant** `POST /v1/agent/ask` → `ai.agent.ask`: up to 4 steps of `agent_system` →
`{"action":"tool"}` runs `ai.tools.run_tool(session, user, ...)` (user injected, `user_id`
from the model ignored), the result goes back inside `<tool_result>` tags with `<`/`>` escaped
→ `{"action":"final"}` → `AgentAnswer` whose sources come from tool results, not from the model.
No sources → `NO_MATCH_TEXT`. `update_application` only returns a `proposed_action`, accepted
only when the question itself asks for a change; `POST /v1/agent/approve {run_id}` executes it once.

**LLM call** `ai.llm.complete_json`: render prompt file → cache lookup (hash of provider, model,
prompt version, input) → provider → strip `<think>` + fences → Pydantic validation → one retry
with the error → `LLMError`. Each attempt writes metadata to `llm_calls` (never prompt text).

## Data flow

```
job boards ─┐
fixtures ───┴─> RawPosting ─> NormalizedPosting ─> postings (+requirements JSON) ─> posting_chunks (EmbeddingVector + embed_model/dim)
CV file ─> text ─> redacted text ─> facts (unconfirmed) ─user─> facts (confirmed) ─> fact_embeddings
postings + facts + preferences ─> matches (MatchResult JSON per user/posting) ─> feed, Slack digest
assistant ─> agent_runs (+ llm_calls) ;  approvals ─> applications + application_events
evals ─> evals/history/runs.jsonl + eval_runs ─> Lab page
```

## Where each contract lives

| Contract | File | Owner |
|---|---|---|
| Tables | `backend/app/models.py` + `backend/alembic/versions/` | Carlos |
| HTTP shapes | `backend/app/schemas.py` (mirrored in `frontend/src/api/types.ts`) | Carlos |
| Ingest shapes | `ingest/contracts.py` | Alejandro |
| Matching shapes | `ml/contracts.py` | Lili |
| LLM provider / embedding shapes | `ai/contracts.py`, `prompts/cv_extract.*`, `prompts/job_extract.*` | Alejandro |
| Agent shapes (tools, `AgentAnswer`) | `ai/contracts.py`, `prompts/agent_system.*`, `prompts/rag_answer.*`, `prompts/judge_*` | Brayan |
| Eval record | `evals/contracts.py` | Alejandro |
| Design tokens | `frontend/src/design/tokens.ts` | David |
| Prose description of all of the above | `docs/CONTRACTS.md` | everyone, same PR as the code change |
