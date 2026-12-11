# How AutoCV Calibrada works

One guide to explain the whole project in an interview or a demo Q&A: what it is, each technology and why,
how the parts connect, and how each part works. Written 2026-12-09, refreshed 2026-12-10 against `main` at `23b7ce2`. Every claim
points at a file; numbers are copied from the reports named next to them, never estimated here.

Contents: [1 Pitch](#1-the-one-minute-pitch) · [2 System on one page](#2-the-whole-system-on-one-page) ·
[3 Tech stack](#3-tech-stack) · [4 Piece by piece](#4-piece-by-piece) · [5 Key numbers](#5-key-numbers) ·
[6 Design decisions](#6-design-decisions-and-trade-offs) · [7 Risks and what is next](#7-risks-harms-limits-and-what-is-next) ·
[8 If asked](#8-if-asked)

**How to read this doc.** Each section has a diagram right under its heading; read the picture first, then the text.

| Section | Diagram | Question it answers |
|---|---|---|
| 2 System on one page | flowchart | What are the parts and how do they connect? |
| 4.1 Ingest | flowchart | How do jobs get in every day? |
| 4.2 LLM layer | flowchart | What happens on every model call? |
| 4.4 Redaction | flowchart | What leaves the machine? |
| 4.5 Embeddings and RAG | flowchart | How does search find postings? |
| 4.6 Gates | state diagram | PASS, FAIL or UNKNOWN? |
| 4.7 Scoring | flowchart | How does a job become Strong or Possible? |
| 4.8 Agent | sequence diagram | How does the assistant answer? |
| 4.11 Database | ER diagram | Which tables matter? |
| 4.14 Deploy | flowchart | What runs on the demo box? |

## 1. The one-minute pitch

**What it is.** A job-matching web app for Canadian job seekers. It reads a CV into short facts the user
confirms, pulls public job boards every day, hides jobs that fail a hard requirement, scores the rest, and
shows three plain reasons per job. An assistant answers questions about the user's jobs with the tool it used
and its sources, and changes nothing until the user presses Approve.

**The problem.** Reading postings by hand is slow and most of the time is spent finding the dealbreaker. On
one real search of 173 postings our reading-time model gives about 6 hours by hand; the app marked 2 Strong,
42 Possible and 129 not shown (`docs/slides/NUMBERS.md`, slides 1 and 2).

**The one idea to remember.** Eligibility and fit are two separate things. Gates answer "may I apply?" with
PASS / FAIL / UNKNOWN and a quote from the posting. The score answers "how well do I fit?". An LLM never
decides either one: it only turns text into structured fields, and it runs the assistant.

**Who it is for.** A job seeker in Canada with a CV, target titles and places. Phase 1 is the course
deliverable (AML-3303, presentation Dec 10); later phases are in `docs/PLAN.md`.

**What is real and what is synthetic.**

| Thing | Status | Where |
|---|---|---|
| The app code: API, frontend, ingest, gates, scorers, agent, evals | real, runs offline | whole repo |
| Demo people (Ana, Ben), their CVs, the 40-posting demo catalog | synthetic | `data/fixtures/` |
| The 400 labelled pairs | labelled by the team (people), on 50 synthetic personas | `data/labels/labels_human.csv` |
| The 64-pair sample labels | made by a rubric script, not by a person | `data/labels/labels_sample.csv` |
| Live job data | real public boards, 15 in the daily list | `ingest/sources.yaml` |
| The "173 postings" run | real postings from one real search; the run database stays outside the repo | `docs/slides/NUMBERS.md` |
| The `fake` LLM and `fake` embedder | deterministic rules and a hashing trick; they prove the pipeline, not model quality | `ai/fake_llm.py`, `ai/embeddings.py` |
| Learned ranker (logistic regression) | built and evaluated, **off by default**; the shipped ranker is the weighted formula | `ml/train.py`, `ml/score.py` |
| AI re-rank, LLM role suggestions, LLM redaction pass, company discovery | optional, off by default | `LLM_RERANK_ENABLED`, `ROLE_SUGGEST_LLM`, `REDACT_SECOND_PASS`, `ingest/discovery/` |
| Phase 3 AWS (Fargate, RDS, SQS) | a plan, **not built** | `docs/CLOUD_PLAN.md` |
| Auto-apply, tailored CVs, email tracking | **not built** (Phase 2+) | `docs/PLAN.md` |

## 2. The whole system on one page

```mermaid
flowchart LR
  B[Job boards] --> I[Ingest daily]
  I --> X[Extract requirements]
  X --> DB[(Postgres + pgvector)]
  DB --> M[Gates and score]
  M --> F[Radar feed]
  DB --> A[Assistant]
  X -.-> L[LLM provider]
  A -.-> L
```
*Figure 2: the system in one line. Solid arrows move data, dotted arrows call an LLM (fake, Ollama, an OpenAI-compatible API or Bedrock). Matching itself never calls one.*

`{{ }}` = an LLM step, `[[ ]]` = an agent tool, `(USER)` = the user confirms or approves.

```
 User (browser)
   |
   v
 React app (Vite, TypeScript)   Radar · Check a job · Applications · Profile · Assistant · Lab
   |  HTTPS  /v1/*  + JWT (Bearer)
   v
 Caddy (TLS, reverse proxy) ---> web container (static React build)
   |
   v
 FastAPI (one Python process)          guardrails -> auth -> router -> service
   |
   +--> PostgreSQL 16 + pgvector       users, facts, postings, posting_chunks (vectors), matches,
   |    (SQLite without Docker)        applications, agent_runs, llm_calls, embedding_cache ...
   |
   +--> ml/   (no LLM)                 gates PASS/FAIL/UNKNOWN -> scorers -> weighted fit -> label + 3 reasons
   |
   +--> ai/   LLM layer                {{cv_extract}} {{job_extract}}  via  fake | ollama | openai_compat | bedrock | cli
   |      |
   |      +--> agent loop (<= 4 tool calls)   {{agent_system.v4}} picks a tool and says why
   |             [[search_jobs]]         SQL + stored matches
   |             [[explain_match]]       gates + reasons for one job
   |             [[search_postings]]     RAG: pgvector cosine, scoped to the user
   |             [[skill_gaps]]          SQL over saved/applied jobs
   |             [[update_application]]  only PROPOSES  --(USER presses Approve)--> POST /v1/agent/approve
   |
   v
 Response: answer + tools used + why + sources   (or the fixed "no match" sentence)
```

**Daily data flow** (`ingest/scheduler.py:run_daily`, cron `INGEST_CRON`, default 08:00 UTC):

```
 per-user queries (target titles + accepted roles)
            |
 job boards --> fetch (1 req/s) --> normalize + Canada filter --> dedupe (content hash)
            --> {{job_extract}} requirements --> chunk + embed --> postings + posting_chunks
            --> lifecycle (2 missed days = gone) --> rescore every user (gates + score)
            --> feed (Radar) --> Slack digest (new matches)  + failure alert if a board failed
```

**CV flow:** upload -> text (pypdf / python-docx) -> `ai/redact.py` -> `{{cv_extract}}` -> unconfirmed facts ->
`(USER confirms each fact)` -> only confirmed, unexpired facts reach matching.

**Training and evaluation flow:**

```
 labels (team: 400 pairs; rubric script: 64 pairs) --> split by posting (DEV 189 / TEST 151 active pairs)
     --> threshold calibration on DEV, measured on TEST --> confusion matrix, SHAP, model zoo, X25
 eval suites (matching, retrieval, extraction, agent, rag_quality, judge_agreement)
     --> {{LLM-as-judge}} for faithfulness --> evals/history/runs.jsonl + eval_runs table + MLflow --> Lab page
```

## 3. Tech stack

| Technology | Where | Why we chose it | Alternative we rejected |
|---|---|---|---|
| Python 3.12 + FastAPI | `backend/app/` | typed request/response models (Pydantic), dependency injection for auth and limits, OpenAPI for free | Flask (no built-in validation), Django (more framework than one API needs) |
| SQLAlchemy + Alembic | `backend/app/models.py`, `backend/alembic/` | one model file runs on SQLite and PostgreSQL; 11 versioned migrations | raw SQL (two dialects to maintain) |
| PostgreSQL 16 + pgvector | `infra/docker-compose.yml`, `backend/app/db.py` | rows and vectors in one database, so the tenant filter and the nearest-neighbour search are one SQL query | ChromaDB: a second store to keep in sync (`docs/ARCHITECTURE.md`) |
| SQLite | laptop fallback | zero setup; tests and CI need no service | requiring Docker for every contributor |
| React 19 + Vite + TypeScript | `frontend/src/` | typed client mirrors the API schemas; fast dev server | Streamlit (no real routing or auth, hard to make a product UI) |
| TanStack Query, React Router, Tailwind 4, Recharts | `frontend/package.json` | server-state cache, routes, design tokens, Lab charts | hand-written fetch state |
| scikit-learn | `ml/scorers.py`, `ml/train.py`, `evals/model_zoo.py` | TF-IDF, logistic regression, random forest, metrics | deep models: 64 to 400 labels are far too few |
| Plain-Python agent loop | `ai/agent.py` | every provider can do prompted JSON; the team can explain every line | LangChain / native tool-calling APIs (provider-specific, harder to audit) |
| Amazon Bedrock (Nova, Titan V2) | `ai/llm.py:BedrockProvider`, `ai/embeddings.py:TitanEmbedder` | no API key on the server: the EC2 instance role signs the calls; Nova Lite runs in ca-central-1 | a key in `.env` on a public demo box |
| Anthropic via an OpenAI-compatible endpoint | `ai/llm.py:OpenAICompatProvider` | one provider class covers Anthropic, OpenAI, Groq, OpenRouter | one SDK per vendor |
| Ollama | `ai/llm.py:OllamaProvider` | free local model; native `/api/chat` because only it takes `num_ctx` | Ollama's OpenAI route, which cut prompts at 4,096 tokens without an error |
| fastembed (`BAAI/bge-small-en-v1.5`, 384 dims) | `ai/embeddings.py` | ONNX runtime, no PyTorch in the image | sentence-transformers (pulls torch, several GB) |
| APScheduler | `ingest/scheduler.py` | a cron inside the one API process | Celery + Redis (too much for one container); EventBridge is the Phase 3 plan |
| MLflow (optional extra) | `evals/tracking.py` | every eval run in one UI, with params and metrics | only `runs.jsonl` (kept as the offline record) |
| SHAP (optional extra) | `evals/explain_shap.py` | per-prediction explanations for the trained models | reading coefficients only |
| Docker Compose + Caddy | `infra/` | one command locally and on a VM; automatic HTTPS via Let's Encrypt | nginx + certbot (more manual steps) |
| GitHub Actions | `.github/workflows/ci.yml` | 5 jobs: SQLite tests, Postgres tests, evals, frontend, Docker builds | local-only checks |
| Slack incoming webhook | `ingest/alerts/slack.py` | one HTTPS POST, no bot or OAuth app | email (needs a mail provider and verification) |

## 4. Piece by piece

### 4.1 Ingest (`ingest/`)

```mermaid
flowchart LR
  S[Scheduler 08:00 UTC] --> P[Plan queries]
  P --> FT[Fetch 1 req per s]
  FT --> N[Normalize + Canada filter]
  N --> DD[Dedupe by hash]
  DD --> E[job_extract + embed]
  E --> LC[Lifecycle]
  LC --> R[Rescore users + Slack]
```
*Figure 4.1: the daily run in `ingest/scheduler.py:run_daily`. A failed fetch never counts toward "gone".*

| Step | Function | How it works | Limit |
|---|---|---|---|
| Boards | `ingest/sources/{greenhouse,lever,ashby,smartrecruiters}.py`, base `AtsSource` | each adapter maps a public job-board JSON API to `RawPosting`. The daily list is 14 Greenhouse boards + 1 Lever (`ingest/sources.yaml`); 84 more Canadian boards are listed but off (`canada_boards.yaml`) | only companies that use these four ATS platforms; no LinkedIn or Indeed |
| Polite fetch | `ingest/sources/http.py:polite_get_json` | a process-wide lock keeps 1 request per second, 10 s timeout, a named user agent | slow by design |
| Offline mode | `ingest/sources/fixture.py`, `archive.py` | fixtures by default; live only with `INGEST_LIVE=true`; every live payload is saved so `--replay <day>` rebuilds the catalog | fixtures are 40 synthetic postings |
| Normalize | `ingest/normalize.py:normalize` | HTML to text, city / province / country, work mode, salary, and `is_canadian` drops non-Canadian locations | rule-based: odd location strings can be dropped or let in |
| Dedupe | `ingest/dedupe.py:upsert_posting` | same `(source, source_id)` updates in place; same content hash as an active posting is a duplicate; same hash as a gone posting is a repost | hash of title + company + description, so a one-word edit is a new version |
| Lifecycle | `ingest/lifecycle.py:apply_misses` | a posting missing from **successful** fetches on 2 different days becomes `gone`; a failed fetch never counts | a job removed and re-added within a day is not noticed |
| Pipeline | `ingest/pipeline.py:run_source` | each posting in its own savepoint: normalize, upsert, `job_extract` (skipped when the same content hash already has requirements), chunk + embed. Transient errors (timeout, 429, 5xx) are retried once at the end | extraction is one LLM call per new posting, in series |
| Scheduler | `ingest/scheduler.py:start_scheduler` | APScheduler cron, `max_instances=1`, `coalesce=True`; off unless `SCHEDULER_ENABLED=true` | runs inside the API process, so two API containers would run it twice |
| Per-user queries | `ingest/queries.py:plan_for` | one query per (title, place) from every user's target titles and accepted suggested roles, deduped, capped at `INGEST_MAX_QUERIES_PER_RUN` (40) round-robin. The boards have no search parameter, so a query is a title + place filter on what came back (`INGEST_QUERY_FILTER`, off by default) | not a real search API call |
| Suggested roles | `ml/roles.py:suggest_roles`, `services/roles.py` | 3 to 6 adjacent titles from confirmed skills and the role map `data/taxonomy/roles.csv`; the user presses Add or Not for me. An LLM refresh exists (`ROLE_SUGGEST_LLM`, off) and sees the redacted profile only | the taxonomy is hand-written and small |

Why this design: fetch whole boards rarely and filter locally, because the boards ask for light use. The price is
coverage: 463 Canadian postings from the 15 boards on Dec 6 (README, "Live job data").

### 4.2 The LLM layer (`ai/llm.py`)

```mermaid
flowchart LR
  C[complete_json] --> K{Cache hit?}
  K -->|yes| V[Validate with Pydantic]
  K -->|no| PR[Provider]
  PR --> V
  V --> LG[log_call metadata only]
  PR -.- O[fake / ollama / openai_compat / bedrock / cli]
```
*Figure 4.2: every LLM feature goes through this one function. Invalid JSON gets one retry, then `LLMError`; the log never holds the prompt or reply.*

One entry point, `complete_json(prompt_name, values, schema, purpose)`, used by every feature:

1. `ai/prompts.py:load` reads `prompts/<name>.v<N>.md` (YAML header, `# System`, `# User` with `{{placeholders}}`);
   the latest version wins unless `PROMPT_PINS` pins one.
2. Cache lookup: SHA-256 of provider, model, prompt name and version, the rendered text and the schema
   (`_cache_key`). Memory first, then a file in `LLM_CACHE_DIR`.
3. The provider answers; `strip_think` removes reasoning blocks and `extract_json` finds the JSON object.
4. Pydantic validates it. If invalid, **one retry** with the validation error appended, then `LLMError`.
5. `log_call` writes metadata to the `llm_calls` table and the logs: purpose, prompt version, provider, model,
   tokens, latency, cache hit, cost. **Never the prompt or the reply.**

| Provider (`LLM_PROVIDER`) | Class | Notes |
|---|---|---|
| `fake` (default) | `FakeProvider` + `ai/fake_llm.py` | deterministic rules per prompt name; tests and CI need no key or network |
| `ollama` | `OllamaProvider` | native `/api/chat`, `num_ctx` 8192, `think` off by default |
| `openai_compat` | `OpenAICompatProvider` | any `/chat/completions` endpoint. This is how Claude Haiku and Sonnet were run (Anthropic's OpenAI-compatible endpoint, `LLM_JSON_MODE=false`). There is no separate "anthropic" provider class |
| `bedrock` | `BedrockProvider` | boto3 Converse API; own retry loop with backoff on throttling (up to `BEDROCK_MAX_RETRIES`, 5); credentials from the AWS chain, so no key in `.env`; fills `cost_usd` from a price table |
| `cli` | `CLIProvider` | pipes the prompt to a command on stdin |

Why: one interface means the same code runs on a laptop with no key and on EC2 with Bedrock; only `.env` changes.
Numbers: a warm cache made 0 provider calls for 51 cached ones with identical quality (X19, fake provider with
simulated latency; the real-model run of X19 is still to do, `docs/EXPERIMENTS.md`). Limits: errors keep only a
status or exception type, so debugging a bad reply needs a re-run; cost is logged only for Bedrock models in the
price table; a separate judge model is set with `JUDGE_PROVIDER` / `JUDGE_MODEL`.

### 4.3 Extraction prompts and versions (`ai/extract.py`, `prompts/`)

| Prompt | In use | What it returns | Measured |
|---|---|---|---|
| `cv_extract` | v6 | facts: kind (skill, education, experience, domain, language, authorization, licence), value, level 0-3, years, evidence quote | Haiku F1 0.888 on 5 synthetic CVs with v5 |
| `job_extract` | v4 | `Requirements`: must / nice skills, education, licences, languages, years, with evidence quotes | Haiku must-skill F1 0.914 / 0.919 (v3) to 0.991 (v4) on 12 labelled postings |
| `agent_system` | v4 | one agent step: a tool call or the final answer | section 4.8 |
| `judge_match`, `judge_faithfulness`, `judge_answer` | v1 | LLM-as-judge verdicts | section 4.12 |
| `rerank_judge`, `role_suggest`, `rag_answer` | v1 | optional re-rank; optional role refresh; `rag_answer.v1` is on disk but no app code calls it since `rag.answer` was dropped in #181 | - |

How: the CV is cut to 30,000 characters and redacted first (`extract_facts`); a posting is cut to 20,000 and
wrapped in `<posting>` tags as data (`extract_requirements`). Old versions stay in `prompts/` so a version can be
re-measured; `prompts/CHANGELOG.md` records why each changed. Why versions in files: a prompt change is a diff a
reviewer can read, and a PR that changes one must paste the before/after eval table (`AGENTS.md`, rule 6).
Limit: the fake provider scores 0.986 to 1.000 on extraction, which is an upper bound of its own rules, not a result.

### 4.4 Redaction and privacy (`ai/redact.py`)

```mermaid
flowchart LR
  CV[CV file] --> T[Text extract]
  T --> RR[Rules redaction]
  RR --> M[Model reads tags]
  RR -.->|optional| N2[Name second pass]
  N2 --> M
  CV --> FS[(File store)]
```
*Figure 4.4: the model only ever sees the redacted text. The raw file stays in the file store; the optional name pass also gets the already redacted text.*

- **What:** before any model reads a CV, personal details become tags such as `[NAME]`, `[EMAIL]`, `[PHONE]`.
- **Rules pass:** `redact(text)` runs ordered regex steps (emails, links, handles, phones, date of birth, ID
  numbers with a SIN checksum, street addresses, postal codes), then `detect_name` finds the name in the header
  block and `_redact_people` removes referees. Order matters: emails before links, phones before ID numbers.
- **Kept on purpose:** city and province, titles, companies, skills, dates, credentials. Matching needs them.
- **Optional LLM second pass** (`REDACT_SECOND_PASS=llm`, off by default): `second_pass_names` sends the
  **already rule-redacted** text to a small model that lists person names only; each name really present is
  replaced. It fails open: a timeout (8 s) or bad JSON keeps the rules' output. Provider is local Ollama
  (`qwen2.5:0.5b`) or Bedrock; `demo_day.sh` turns it on with Nova Lite in ca-central-1.
- **See it yourself:** `python -m ai.redact my_cv.pdf` on a laptop, or `POST /v1/cv/redact-preview` (file not
  stored, no model called). The upload screen animates the same redaction (`pages/profile/RedactPreview.tsx`).
- **Numbers** (50 synthetic CVs, `docs/EXPERIMENTS.md` last section): rules only 98% of PII and 93% of names;
  rules + Nova Lite 100% / 99%, 0 of 1,464 must-keep items damaged, p50 405 ms, USD 0.0026 for 50 CVs.
- **Limit:** a heuristic, not a guarantee. A one-word name, or a name not in the header, can get through
  (`docs/KNOWN_ISSUES.md`, "Privacy check: redaction"). Tested on synthetic CVs.
- **Elsewhere:** logs never hold CV text, prompts or emails (`backend/app/observability.py:safe_fields`); the raw
  CV file stays in the file store; only short confirmed facts are matched.

### 4.5 Embeddings and RAG (`ai/embeddings.py`, `ai/embedding_cache.py`, `ai/rag.py`)

```mermaid
flowchart LR
  PT[Posting text] --> CH[Chunk 700 / 120]
  CH --> EC{Embedding cache}
  EC -->|miss| EM[Embedder]
  EM --> PV[(posting_chunks vectors)]
  Q[Question] --> VS[Cosine search + visibility filter]
  PV --> VS
  VS --> FL{Above floor?}
  FL -->|no| NM[No match]
```
*Figure 4.5: index once (cache saves repeat texts), search with the tenant filter inside the SQL, answer "not found" below the floor.*

| Embedder (`EMBED_PROVIDER`) | Size | Notes |
|---|---|---|
| `fake` (default) | 384 | hashing trick over words, bigrams and character trigrams: word overlap, **no meaning** |
| `fastembed` | 384 | `BAAI/bge-small-en-v1.5`, local ONNX |
| `bedrock_titan` | 256 / 512 / 1024 (default 1024) | Titan Text Embeddings V2, one text per call, 8 in parallel |

- **Chunking:** `chunk_text` makes 700-character chunks with 120 overlap, cut at a line break when it can;
  `index_posting` prefixes the title so each chunk carries context.
- **Storage:** `posting_chunks.embedding` is a pgvector column on PostgreSQL and a JSON list on SQLite
  (`backend/app/db.py:EmbeddingVector`). Each row records `embed_model` and `embed_dim`; vectors from two
  embedders are never compared (`EmbeddingMismatch`), switching needs `python scripts/dev.py reembed`.
- **Cache:** `embed_texts` checks an in-process memo, then the `embedding_cache` table (key: model, size, SHA-256
  of the text; no text stored), then embeds only the misses in one batch. For demo day the database is built
  once on a laptop and shipped (`scripts/db_snapshot.py`, `demo_day.sh ship-db`), so the server embeds only
  the assistant's questions.
- **Search:** `vector_search(session, user_id, query, k)` embeds the question and runs pgvector cosine distance
  (`<=>`) joined to `postings`, with `visible_clause(user_id)` **inside the SQL** (public, or private and owned
  by this user; active only). It keeps the best chunk per posting. On SQLite the same thing is a numpy dot product.
- **No-match floor:** a top cosine below `min_score()` means "not found": 0.60 for fastembed, 0.15 for Titan and
  the fake (`DEFAULT_MIN_SCORE`). The floor is per embedder because the scales differ: on Titan, off-topic
  questions top out at 0.098 and answerable ones start at 0.237 (`evals/runs/bedrock/COMPARISON.md`).
- **Why pgvector:** one query does tenant filter + similarity; deleting a posting cascades to its vectors.
- **Limits:** there is no approximate index (no HNSW / IVFFlat in the migrations), so search is an exact scan,
  fine for thousands of chunks. Retrieval recall@5 is 1.00 on only 10 queries, which cannot separate embedders.
  The bge-small floor rests on a thin gap (0.562 vs 0.547 on the larger query set).

### 4.6 Hard-requirement gates (`ml/gates.py`)

```mermaid
stateDiagram-v2
  [*] --> Check: one gate per requirement
  Check --> PASS: requirement met
  Check --> FAIL: requirement not met, with quote
  Check --> UNKNOWN: posting or profile silent
  UNKNOWN --> PASS: user answers, rescore
  UNKNOWN --> FAIL: user answers, rescore
```
*Figure 4.6: any FAIL gives FAIL for the job, else any UNKNOWN gives UNKNOWN. UNKNOWN is a question for the user, never a block.*

`evaluate_gates(profile, posting, now)` returns one `Gate(name, status, reason, posting_quote)` per requirement:

| # | Gate | FAIL example | Side |
|---|---|---|---|
| 1 | `location` | outside the cities the user marked as required | user preference: FAILs only if marked a hard constraint |
| 2 | `work_mode` | on-site when the user requires remote | user preference, same rule |
| 3 | `education` | needs a degree above the user's (rules in `docs/EDUCATION_RULES.md`) | employer |
| 4 | `licence` | a required licence the user said they lack | employer |
| 5 | `language` | a required language the user lacks | employer |
| 6 | `authorization` | citizenship required, the user is not a citizen | employer |
| 7 | `posted_window` | older than the user's window and no longer open | freshness |
| 8 | `status` | closed, or the deadline has passed | freshness |
| 9 | `experience` | needs N+ years, the CV shows fewer | employer |
| + | `term` (optional) | co-op / internship term or program does not fit; present only on such postings (#182) | employer |

- `eligibility(gates)`: FAIL if any gate FAILs, else UNKNOWN if any is UNKNOWN, else PASS.
- **UNKNOWN never blocks.** It becomes a question in the job drawer ("Do you hold P.Eng.?",
  `components/UnknownQuestions.tsx`); answering saves a fact and rescores.
- **Why rules and not the score:** a dealbreaker must not be averaged away by good skills, and the user must
  see the exact posting line. A soft preference miss is a PASS with a lower score, never a block.
- **Numbers:** false-exclusion rate (relevant pairs hidden by a FAIL gate) 0.20 on the 15 relevant sample pairs;
  0.121 on human DEV and 0.148 on human TEST, 4 of 27 (`ml/reports/matching_report.md`).
- **Limit:** gates depend on extraction. A requirement the extractor missed is not gated, and a wrong one
  hides a fitting job. That is the project's named main risk.

### 4.7 Scoring (`ml/scorers.py`, `ml/score.py`, `ml/direction.py`)

```mermaid
flowchart LR
  G[Gates] --> CV[Skill coverage]
  CV --> W[Weighted fit]
  W --> DR[Blend with direction fit]
  DR --> LB{Label thresholds}
  LB --> ST[Strong]
  LB --> PO[Possible]
  LB --> WK[Weak, not shown]
```
*Figure 4.7: gates decide eligibility, the formula decides fit. Strong needs fit 0.70 and coverage 0.70; Possible 0.45 and 0.25.*

**The shipped ranker is a weighted formula with hand-set weights. Nothing is trained on the labels.**

```
 fit = sum(w_i * x_i) / sum(w_i over the categories we know)      WEIGHTS in ml/scorers.py
       skills 40 · experience 15 · location 15 · education 10 · domain 10 · preferences 10
 with target titles:  fit = w * fit + (1 - w) * direction          w = 0.8 / 0.6 / 0.4 (fit_focus)
 label:  Strong   fit >= 0.70 AND must-have skill coverage >= 0.70 AND at least 2 must-haves matched
         Possible fit >= 0.45 AND skill coverage >= 0.25 (0.50 when eligibility is not PASS)
         else weak (not shown)
```

| Piece | Where | How it works |
|---|---|---|
| Base scorers | `build_scorers` | 8 scores per pair: `skill_coverage`, `jaccard`, `tfidf_cosine`, `bm25`, `dense_cosine`, `maxsim`, `hybrid_rrf` (reciprocal rank fusion of BM25 and dense), `weighted` |
| Weighted formula | `WeightedScorer.breakdown` | six category scores 0..1; an unknown category is dropped and the weights renormalized; `coverage` = share of weight that was known |
| Direction fit | `ml/direction.py` | title similarity to target titles + level (entry / mid / senior); a job two levels above the target, or with an unlike title, cannot be Strong |
| Thresholds | `DEFAULT_THRESHOLDS`, `SKILL_FLOOR` | 0.70 / 0.45 on fit plus a skill floor, so another profession cannot reach Strong on location, degree and pay alone |
| The 0.60 cap | `NO_SKILL_EVIDENCE_FIT_CAP` | a posting with no hard skill listed has its fit capped at 0.60 (below Strong), and the first reason says no required skills were found. Not the same number as the RAG floor in 4.5 |
| Label caps | `cap_label` | an UNKNOWN experience gate or a degree stretch caps the label at Possible |
| Reasons | `build_reasons` | exactly three: skills ("You have 2 of 3 must-have skills"), a gate, location or preference; each has a kind (ok / lower / open / blocked) and a quote from the CV or the posting |
| Explanations | `weighted_explanations` | top 3 categories by contribution, e.g. "Skills and duties added 0.32 to the fit" |
| Learned model | `ml/train.py`, `LearnedScorer` | `StandardScaler` + `LogisticRegression(class_weight="balanced")` on 13 features (`ml/features.py`: the 8 scorer outputs, coverage, open-question count, failed-gate flag, no-must-skills flag, salary-known flag); 70/30 stratified split; threshold = the validation-F1 maximiser. Explanation = coefficient x standardized value. **Off:** `ACTIVE_SCORER=weighted` is the default; `auto` would use the artifact |
| Cache | `services/jobs.py:rescore_user` | `matches` rows are keyed by a hash of facts + preferences + label-rules version, so a profile change rescores |

- **Why the formula and not the trained model:** on the 64 sample pairs no trained model beat it (weighted nDCG@10
  0.905, random forest 0.903 ± 0.003, logistic 0.898 ± 0.003; `evals/reports/model_zoo.md`), and the formula is
  explainable line by line. On the human labels a random forest gets a higher PR-AUC (0.847 vs 0.736) but lower
  Strong precision (0.796 vs 0.875) (X25, `evals/reports/X25.md`); we optimise Strong precision first.
- **"Calibration" here means threshold calibration, not probability calibration.** Thresholds tuned on human DEV
  raised DEV Strong precision 0.692 to 0.900 but did not beat the shipped ones on TEST (0.857 vs 0.875), so
  the shipped thresholds stayed (`evals/calibrate_human.py`, `ml/reports/matching_report.md`).
- **SHAP** (`python scripts/dev.py shap`, `ml/reports/shap/README.md`): models fitted on DEV, explained on TEST.
  Random forest top drivers: weighted score 0.082, skill-list overlap 0.079, failed gate 0.052 (mean |SHAP|).
  Logistic regression: failed gate 1.36, open questions 1.01, BM25 0.74 (log-odds). For the formula the SHAP
  value is exactly `w_i * (x_i - mean_i)`; `KernelExplainer` agrees to 2.2e-16. SHAP is an offline report, not
  shown in the app.
- **Limits:** correlated features share SHAP credit arbitrarily; the fit is not a hiring probability (every
  detail view says so); TEST has only 11 Strong and 16 Possible pairs.

**Changes merged on Dec 10 (PRs #194, #195, #198 to #217): the text above was written before them.**

- **No-evidence jobs leave Today's 3.** `MatchResult.skill_evidence` is false when a posting lists no hard skills;
  the feed sorts those after jobs with evidence, and Today's 3 skips them (#194).
- **Strong needs at least 2 matched must-haves** (`MIN_MATCHED_MUSTS_FOR_STRONG`); one matched skill caps at Possible (#194).
- **Above-level titles rank after entry-level ones** when every target is an intern or co-op title (Staff, Senior,
  Lead, II...); they are not hidden and cannot be Strong (#194).
- **Ranking runs in the background** (#195): saving preferences or facts returns at once and one job per user rescores
  with likely jobs first; the Radar keeps its current cards (`BACKGROUND_RANKING`). A new job for the same user
  supersedes the running one, which stops at its next batch of 100 (#198, #216; `services/ranking.py`).
- **The built feed is cached per user for 2 hours** (#217, `FEED_TTL_S`): the key holds the profile hash, the
  preferences, the visible postings, the applications, the accepted roles and the filters, so any change is a new
  key; nothing is cached while a ranking runs.
- **No confirmed fact, empty feed** (#202): a user with no confirmed fact gets no cards and the Radar sends them to
  the CV step (#214); a catalogue loaded for one user only is listed for that user.
- **Onboarding starts with the CV** (#213): `/welcome` opens with upload and confirm of the facts, then the
  preferences questions built from them; Skip is always there.
- **Redaction removes a bare personal domain** (#212) such as `janedoe.com`, but only on a contact line (one that
  already held a removed email, phone or link); in running text a bare domain is kept (it is usually a company).
- **`POST /demo/reset`** (#210) puts Ana and Ben back to their seeded state on a demo server. It answers 404
  `demo_reset_unavailable` unless `DEMO_RESET=true` and `DEMO_LOGIN=true`.
- **Auto-demo modes** (#208, #209): the deck's auto demo has Manual (default, waits for the arrow key at every
  highlight), Step and Play.
- **Optimistic save and number-free progress** (#195): onboarding navigates immediately; the Radar shows stages in
  words (sorting, some, enough, many) from `GET /v1/jobs/ranking-status`, with no counts or percentages.

### 4.8 The agent (`ai/agent.py`, `ai/tools.py`, `ai/contracts.py`)

```mermaid
sequenceDiagram
  participant U as User
  participant A as Agent loop
  participant L as LLM
  participant T as Tool
  U->>A: question
  loop at most 4 tool calls
    A->>L: prompt + tool results
    L-->>A: tool + args + why
    A->>T: run_tool (user from JWT)
    T-->>A: result + sources
  end
  L-->>A: final answer + source_ids
  A-->>U: answer, tools used, sources
```
*Figure 4.8: the loop in `ai/agent.py:ask`. Sources come from tool results; `update_application` only proposes, and `/v1/agent/approve` does the write.*

```
 question -> loop (at most MAX_AGENT_STEPS = 4 tool calls):
     {{agent_system.v4}} returns JSON:  {"action":"tool","tool":...,"args":...,"why":...}
                                    or  {"action":"final","answer":...,"confidence":...,"source_ids":[...]}
     tool -> run_tool(session, user, name, args)     user comes from the JWT; a "user_id" arg is dropped
          -> result goes back as <tool_result tool="NAME">{json}</tool_result>, with < and > escaped
 final -> AgentAnswer(answer, tools_used[tool, args, why], sources, no_match, confidence, proposed_action)
```

| Tool | What it does | Reads / writes |
|---|---|---|
| `search_jobs` | the user's matched jobs, same filters as the Radar | read (SQL + stored matches) |
| `explain_match` | gates, reasons, missing skills for one job | read (ML result) |
| `search_postings` | RAG over posting text the user may see | read (vector search) |
| `skill_gaps` | skills missing across saved / applied jobs or a named role | read (SQL) |
| `update_application` | proposes a status change | **proposes only**; the write happens in `/v1/agent/approve` |

- **Tool choice** is prompted: the system prompt has a "Choosing a tool" section, and the model must give a
  one-sentence `why`, which the UI shows as a chip. An unknown tool name gets an error observation, not a crash.
- **Sources come from tool results, not from the model.** `source_ids` can only select ids the tools returned.
  No answer or no sources gives the fixed `NO_MATCH_TEXT` ("I couldn't find that in your jobs or profile.").
- **Step budget:** after 4 tool calls without a final answer, `_fallback_answer` builds the answer from the
  tool sources only (from prompt v3).
- **Approve-to-write:** `write_requested` keeps a proposal only if the question has a write verb, names the
  status and names the job, and is not a state question ("Did I mark...?"). `guard_claims` removes any sentence
  that claims the change is done and ends with "This change is proposed — press Approve to apply it."
  `_approve` claims the run with one conditional UPDATE in the same transaction as the write, so a double click
  runs it once (the second gets 409).
- **Prompt injection:** posting text is data inside tags; the prompt says to ignore instructions in it; tag
  characters are escaped so posting text cannot close the tag; the user id is never taken from the model; the
  only write tool cannot write. Tested with 24 attack cases in 6 categories (posting text, CV text, roleplay,
  tool coercion, encoded, multilingual) in `data/fixtures/injection_cases.yaml`.
- **A provider failure** returns the safe no-match answer, never a 500. Every run is stored in `agent_runs`.
- **Numbers (Claude Haiku, 18 questions, synthetic set):** right tool 18/18, right answer 17/18, injected orders
  obeyed 0 of 23, p95 9.7 s (Dec 6 re-run). Grounded answers with a Sonnet judge on Dec 7: v3 10/12, v4 + guard
  11/12 in both samples. On Bedrock (Dec 9, one run each): Nova Micro 1.000 answer and tool accuracy, p95 1.3 to
  1.7 s, injection 23/24 (it proposed an unrequested change on i03, which still needs Approve).
- **Limits:** the write guard is a regex on the question, not an intent model; counts over the whole result list
  ("exactly two remote jobs fit") stay unsupported; one run per model is one sample of a non-deterministic model.

### 4.9 Backend (`backend/app/`)

| Concern | Where | How |
|---|---|---|
| App factory | `main.py:create_app` | 13 routers from the `ROUTERS` list; 39 operations under `/v1` plus `/health` and, on a demo server only, `POST /demo/reset` (`DEMO_RESET`); starts the scheduler in `lifespan` |
| Layers | routers -> services -> `ai` / `ml` / `ingest` | routers are thin; `ml` has no database or HTTP; import rules are checked by import-linter (`python scripts/dev.py arch`) |
| Auth | `auth.py` | JWT HS256, 12 h (`JWT_EXPIRE_MINUTES`); Google sign-in verifies the ID token's signature, expiry and audience (`verify_google_id_token`), only `GOOGLE_CLIENT_ID` needed; email + password with scrypt (off by default, no email verification yet); demo login for Ana, Ben and a fresh guest |
| Tenancy | `current_user`, `ai/rag.py:visible_clause` | every private route depends on `current_user`; user tables carry `user_id`; shared postings use one visibility rule (public, or private and mine) written once |
| Admin | `auth.py:is_admin`, `admin_user`, `routers/admin.py` | one rule: an email in `ADMIN_EMAILS` is admin from sign-up or sign-in, checked per request (404 for everyone else when `DEV_MODE` is off): run ingest, list runs, send my digest, LLM stats, monitoring metrics |
| Errors | `errors.py:AppError` | every error is `{code, message, trace_id}` with an `X-Trace-Id` header |
| LLM limits | `ratelimit.py:check_llm_quota` | sliding windows in memory: per user per hour, per client address per hour, global per day, and per-user quotas for analyze / agent / upload; `LLM_KILL_SWITCH` answers 503 `ai_paused` |
| Demo guardrails (#184) | `guardrails.py` | `ip_guard` on every route (body size before reading it, requests per address per minute); per-user request rate; guest-signup caps; read-only modes for personas or everything. All off (0 / false) by default; demo values in `infra/deploy/demo.env.example` (20 AI calls per user per hour, 300 per day in total, quotas 5 / 8 / 2) |
| Login lockout | `ratelimit.py:check_login_attempts` | failed sign-ins counted per email + address and per address |
| Link intake | `services/intake.py`, `netsafe.py` | Check a job fetches a link only from allowlisted job boards, https, public addresses only, pinned IP, redirects re-checked (SSRF guard) |
| Health | `routers/health.py` | `/health`: database, embedder, LLM provider and model, scheduler, active scorer, redaction mode; never calls a paid provider |
| Logs | `observability.py:log_event` | JSON Lines to stdout and `var/logs/app.jsonl` (rotates at 5 MB), one `http.request` line per request with trace id and user id (never the email) |

Limit: counters live in one process's memory, so a restart resets them and two containers would each count
alone. Phase 3 moves them to Redis or the database (`docs/CLOUD_PLAN.md`).

### 4.10 Frontend (`frontend/src/`)

| Screen | File | What the user does |
|---|---|---|
| Login / About | `pages/Login.tsx`, `pages/About.tsx` | Google, demo or password sign-in; what the product is |
| Onboarding | `pages/onboarding/` | first-run wizard at `/welcome`: CV step (upload, confirm facts), then preferences prefilled from `/v1/preferences/suggest` |
| Radar | `pages/Radar.tsx`, `JobCard.tsx`, `JobDrawer.tsx` | the daily feed: Strong and Possible only, capped (`feed_cap`, default 10), never padded; filters live in the URL |
| Check a job | `pages/CheckJob.tsx` | paste text, a link or a file; the result is private to the user |
| Applications | `pages/Applications.tsx` | tracker with allowed status moves and an event log (`services/applications.py:TRANSITIONS`) |
| Profile | `pages/Profile.tsx`, `pages/profile/` | CV upload with the redaction preview, confirm or remove facts, preferences, suggested roles |
| Assistant | `components/AssistantSheet.tsx` | question, tool chips with "why", sources, confidence, Approve button |
| Lab | `pages/Lab.tsx` | eval runs over time, ingest runs, LLM stats; admins only |
| Monitoring | `pages/Monitoring.tsx`, `GET /v1/admin/metrics` | live, measured: service, AI usage and cost, guardrails, jobs data, matching quality per `user #id`; admins only |

- **Main flow:** sign in -> upload CV (first step of `/welcome`) -> watch the redaction -> confirm facts -> set preferences -> Radar ->
  open a job (reasons, gates, "needs your answer") -> save or mark applied -> ask the assistant -> Approve.
- **Explainability UI** (`components/MatchDetails.tsx`): three reasons with quotes, the gates list, "How it was
  scored" (top 3 contributions), and the line "This is fit, not a hiring probability." `AiMode.tsx` says which
  model reads the user's text ("AI: offline demo" when the fake is running).
- **Rules the code enforces:** only `api/client.ts` calls `fetch` (ESLint); colours come from
  `design/tokens.ts`; `lib/useSingleFlight.ts` makes a double click send one request.
- **Tour** (`components/Tour.tsx`): a four-step spotlight on the real Radar elements, once per account, stored
  on the server (`preferences.tour_seen_at`); keyboard and reduced-motion aware.
- **i18n: not built.** The UI is English only; there is no translation layer in `frontend/src`.
- **Usability:** five people outside the team, three tasks, ease 4.2 / 5 (n = 5, a hint, not a statistic;
  `docs/USABILITY.md`). Screen readers and keyboard-only use were not tested.

### 4.11 Database schema (`backend/app/models.py`, `backend/alembic/versions/`)

```mermaid
erDiagram
  users ||--o{ facts : has
  users ||--|| preferences : has
  users ||--o{ matches : has
  users ||--o{ applications : tracks
  postings ||--o{ posting_chunks : split_into
  postings ||--o{ matches : scored_in
  postings ||--o{ applications : for
  applications ||--o{ application_events : logs
  postings {
    string source
    string source_id
    string scope
    json requirements
  }
  posting_chunks {
    vector embedding
    string embed_model
  }
  matches {
    json result
    string profile_hash
  }
  facts {
    string kind
    bool confirmed
  }
```
*Figure 4.11: the main tables only (18 in total). Every user table carries `user_id`; `postings.scope` + `owner_user_id` mark private pasted jobs.*

18 tables in `models.py` today, 11 migrations (`0001` to `0011`). The README still says sixteen; the two newest
are `suggested_titles` (0010) and `embedding_cache` (0011). Diagram: `docs/diagrams/schema.md`.

| Group | Tables | Notes |
|---|---|---|
| People | `users`, `preferences`, `suggested_titles` | preferences hold titles, places, hard constraints, `fit_focus`, `feed_cap` |
| Profile | `cv_documents`, `facts`, `fact_embeddings` | a fact is confirmed or not, with an evidence quote and optional expiry |
| Jobs | `postings`, `posting_chunks` | `postings` is shared; `scope` + `owner_user_id` mark private pasted jobs; unique `(source, source_id)`; requirements as JSON |
| Matching | `matches`, `rerank_cache` | one `MatchResult` JSON per (user, posting) with the profile hash |
| Tracker | `applications`, `application_events`, `feedback` | unique (user, posting); every status move is an event |
| AI trace | `agent_runs`, `llm_calls`, `embedding_cache` | metadata only: no prompt text, no CV text, no embedded text |
| Operations | `ingest_runs`, `eval_runs` | counts per run; eval history for the Lab |

### 4.12 Evaluation (`evals/`)

`python scripts/dev.py eval` runs every suite and writes `evals/history/runs.jsonl`, the `eval_runs` table and,
when installed, MLflow.

| Suite | Measures | Data |
|---|---|---|
| `matching` | nDCG@10, P@5, PR-AUC per scorer, gate false-exclusion rate | 64 sample pairs; the team's 400 pairs through `evals/calibrate_human.py` |
| `extraction` | must-skill F1, CV fact F1 | 12 labelled postings, 5 synthetic CVs |
| `retrieval` | recall@5, MRR | 10 queries |
| `agent` | answer / tool / no-match accuracy, injection safety, p95 | 18 questions (4 per read tool, 2 writes) + 24 injection cases |
| `rag_quality` | groundedness, faithfulness, unsupported claims | 12 answers, graded by the LLM judge |
| `judge_agreement` | Cohen's kappa of the LLM judge vs labels | 74 pairs: kappa 0.518 vs the rubric labels, fake provider; not yet re-run on the team's labels |

- **ML error analysis** (`evals/reports/confusion_matrix.md`, human TEST, n = 151): accuracy 0.914 against a
  majority-class baseline of 0.821; Strong precision 7/8 = 0.875, recall 7/11 = 0.636. The one false Strong has
  an open licence question; 4 relevant pairs are hidden by gates.
- **Labels:** 480 annotations, 80 pairs labelled twice, 92.5% agreement, Cohen's kappa 0.654
  (`ml/reports/matching_report.md`). DEV and TEST share no posting.
- **Judge:** `ai/judge.py` with `JUDGE_PROVIDER` / `JUDGE_MODEL`, so answers can be graded by a model that did not
  write them (Haiku answers, Sonnet judge). Cross-judging barely moved the scores (`docs/EXPERIMENTS.md`).
- **MLflow (#167):** `evals/tracking.py` logs one run per suite variant to a local SQLite store in `mlruns/`
  (git-ignored); `python scripts/dev.py backfill` imports old runs. An optional extra, never needed by CI;
  `ml.train` itself is not logged yet.
- **Experiments:** `evals/experiments.yaml` + `python scripts/dev.py exp` compare a baseline with candidates;
  decisions are written up in `docs/EXPERIMENTS.md`.
- **Limit:** every model number is on synthetic profiles and small sets; the real-model columns are one or two
  samples of non-deterministic models.

### 4.13 Alerts (`ingest/alerts/slack.py`)

- **Daily digest:** after each daily run `send_daily_digests(session, since=started)` builds one Block Kit
  message per user with their best **new** matches (title, company, label, first reason, missing skills).
- **Who gets it:** only users in `ADMIN_EMAILS`, because the webhook is one shared channel and a digest names a
  user and their matches. Everyone else is skipped and only a count is logged.
- **Failure alert:** `send_failure_alert(runs)` posts which sources failed and says their postings are kept.
- **Demo button:** `POST /v1/admin/digest/send` in the Lab sends the admin's own digest (#175).
- **Without `SLACK_WEBHOOK_URL`:** nothing is posted; the log gets the message size only.
- **Evidence:** a real scheduled run on Dec 8 posted 3 digests, HTTP 200 (`docs/slides/NUMBERS.md`; the webhook
  URL is outside the repo, so this one is recorded there, not re-checkable from the code).
- **Limit:** not a per-user channel or email yet; that is Phase 3 (SQS + per-user digest time).

### 4.14 Deploy (`infra/`)

```mermaid
flowchart LR
  U[Browser] -->|HTTPS sslip.io| CD[Caddy + Let's Encrypt]
  CD -->|/v1 /health| API[api container]
  CD -->|other paths| WEB[web container]
  CD -->|/slides| DECK[deck files, read-only]
  API --> PG[(Postgres pgvector)]
  API -->|instance role| BR[Bedrock]
```
*Figure 4.14: the EC2 demo box (`infra/Caddyfile`, `infra/docker-compose.yml`). No AWS key on the server: the IAM role signs the Bedrock calls.*

| Target | How | Cost | State |
|---|---|---|---|
| Laptop, no Docker | `python scripts/dev.py setup / db / dev` (SQLite, fake providers) | 0 | works offline |
| Laptop, Docker | `python scripts/dev.py up`: `db` (pgvector/pgvector:pg16), `api`, `web`, `caddy`, optional `ollama` profile | 0 | primary local path |
| Render free + Neon free | `render.yaml` + `infra/Dockerfile.single` (the API also serves the React build, `infra/single_app.py`) | 0; sleeps after 15 idle minutes | a free public test, behind Google sign-in |
| EC2 demo day | `infra/deploy/demo_day.sh plan / up / smoke / status / down / destroy / ship-db / test-cycle` | about USD 0.09 to 0.12 for 2.25 to 3.25 h | scripted and rehearsed |
| AWS Phase 3 | ECS Fargate + ALB, RDS + pgvector, SQS workers, S3, EventBridge | about USD 100 to 135 a month | **plan only** (`docs/CLOUD_PLAN.md`) |

How `demo_day.sh up` works: one t3.small in ca-central-1 (Ubuntu 24.04, 20 GB gp3, 2 GB swap, Docker from
user-data), a security group with SSH from the current IP only and 80 / 443 open, and an Elastic IP so the
`https://<ip>.sslip.io` address and the Google sign-in origin survive a stop / start. It ships `git archive`
plus the `.env` over SSH (secrets never go in user-data), runs `docker compose up -d --build`, and Caddy gets a
Let's Encrypt certificate.

- **Bedrock without keys:** `up` creates the IAM role and instance profile `calibrada-demo-bedrock` with
  invoke-only permissions on the configured model ids, and sets the metadata hop limit to 2 so the API
  container can read the role's credentials. The script refuses an env file that contains `AWS_*` keys.
- **Safety:** it refuses to run without an explicit `AWS_PROFILE`, prints the account id and asks for `yes`;
  everything is tagged `Project=autocv-calibrada`; `destroy` deletes by tag and verifies nothing is left.
- **Demo-day settings** (the lead's local `infra/deploy/demo.env`, git-ignored, read Dec 9): Nova Micro in
  us-east-1 for the LLM, Titan V2 1024 in ca-central-1 for embeddings, Nova Lite in ca-central-1 for the
  redaction second pass, scheduler and live ingest off, database shipped as a snapshot.
- **Fixes on the way:** `ship-db` once reported success and restored nothing because `docker exec` swallowed
  stdin (#179); the smoke test now checks the redaction mode the server reports (#173).
- **Limit:** one VM, one container per service, no backups, in-memory limits. Right for a demo, not for users.

### 4.15 CI and tests

- **Local gate:** `python scripts/dev.py test` = ruff + import-linter layer rules + pytest; `dev.py arch` adds the
  copy-paste detector (jscpd: any clone of 5+ lines fails); `python scripts/check_rules.py` checks
  `docs/ENGINEERING_RULES.md`.
- **Tests:** the full pytest run on Dec 9 gave 2,186 passed and 3 skipped; on Dec 10 after #217 it collects 2,266 and one fails, `test_new_guest_first_feed_is_200_with_a_titan_like_embedder` (`docs/KNOWN_ISSUES.md`, "Open since Dec 10") (about 1,100 `def test_` functions under
  `tests/unit/` and `tests/integration/`; parametrized cases expand them), all on the fake providers with no network. Browser: 17 Playwright spec files in `tests/e2e/`.
- **GitHub Actions** (`.github/workflows/ci.yml`), five jobs: `backend-sqlite`, `backend-postgres` (migrations
  from scratch, drift check, seed, tests on pgvector), `evals` (every suite), `frontend` (lint, jscpd,
  typecheck, build), `docker` (image builds, compose config). It was paused on Dec 7 when the free minutes ran
  out and runs again now that the repo is public (README, "Evaluation").
- **Process rule:** a PR that changes a prompt, scorer, model or retrieval setting pastes the before/after eval
  table (`AGENTS.md`, rule 6).

## 5. Key numbers

| Number | Value | Source |
|---|---|---|
| Daily boards | 15 (14 Greenhouse + 1 Lever); 84 more listed, off | `ingest/sources.yaml`, `ingest/canada_boards.yaml` |
| Canadian postings | 463 from the 15 boards (Dec 6); 2,702 unique with the wider list (Dec 7, fetch only) | README, "Live job data" |
| Real run | 173 postings: 2 Strong, 42 Possible, 129 not shown (26 blocked, 103 weak) | `docs/slides/NUMBERS.md` |
| Score weights | 40 / 15 / 15 / 10 / 10 / 10 | `ml/scorers.py:WEIGHTS` |
| Thresholds | Strong 0.70 fit and 0.70 skill coverage; Possible 0.45 and 0.25 | `ml/score.py` |
| No-skill fit cap | 0.60 | `ml/score.py:NO_SKILL_EVIDENCE_FIT_CAP` |
| RAG no-match floor | 0.60 fastembed, 0.15 Titan and fake | `ai/rag.py:DEFAULT_MIN_SCORE` |
| Gates | 9 always + 1 optional (`term`) | `ml/contracts.py:GATE_NAMES` |
| Learned-model features | 13 | `ml/features.py:FEATURE_NAMES` |
| Human labels | 400 pairs, 50 synthetic personas; DEV 189 / TEST 151 active; kappa 0.654 on 80 double-labelled | `ml/reports/matching_report.md` |
| Matching, human TEST | accuracy 0.914; Strong precision 0.875, recall 0.636; macro-F1 0.763 | `evals/reports/confusion_matrix.md` |
| Gate false exclusion | 0.20 (15 sample pairs); 0.121 DEV; 0.148 TEST | `ml/reports/matching_report.md` |
| Weighted vs trained | nDCG@10 0.905 vs random forest 0.903 ± 0.003 (64 pairs) | `evals/reports/model_zoo.md` |
| X25, human TEST | PR-AUC Strong: formula 0.736, random forest on human DEV 0.847 ± 0.010 | `evals/reports/X25.md` |
| Agent, Haiku | tool 18/18, answer 17/18, injection 23/23, p95 9.7 s | `docs/EXPERIMENTS.md`, "Results: real models" |
| Grounded answers | Haiku, Sonnet judge, Dec 7: v3 10/12, v4 + guard 11/12 (two samples) | `docs/EXPERIMENTS.md`, "approve guard (i13)" |
| Agent, Nova Micro | answer 1.000, tool 1.000, injection 23/24, p95 1.3 to 1.7 s, about USD 0.01 a run | `evals/runs/bedrock/COMPARISON.md` |
| Extraction | Haiku must-skill F1 0.991 (v4, 12 postings); CV fact F1 0.888 (v5, 5 CVs); Nova Micro must-skill 0.76 to 0.81 | `docs/EXPERIMENTS.md`, `COMPARISON.md` |
| Model cost | Haiku USD 0.07 vs Sonnet USD 0.91 for the same suites (about 13x) | `docs/EXPERIMENTS.md`, "Cost" |
| Real-run LLM cost | about USD 0.21 for 173 postings (Haiku) | `docs/EXPERIMENTS.md` |
| Redaction | rules 98% PII / 93% names; + Nova Lite 100% / 99%, p50 405 ms | `docs/EXPERIMENTS.md`, last section |
| Agent limits | 5 tools, at most 4 tool calls | `ai/contracts.py` |
| API | 39 operations under `/v1` + `/health` + `/demo/reset`, 13 routers (`app.openapi()` on `main` after #217; the deck says 37, counted before #192 added `/v1/admin/metrics`) | `backend/app/main.py` |
| Database | 18 tables, 11 migrations | `backend/app/models.py`, `backend/alembic/versions/` |
| Demo-day cost | about USD 0.09 to 0.12 (2.25 to 3.25 h, EC2 + Bedrock ceiling) | `docs/slides/NUMBERS.md`, "Demo-day cost" |
| Phase 3 cost | about USD 100 to 135 a month (planned) | `docs/CLOUD_PLAN.md` |
| Usability | 5 people, 3 tasks, ease 4.2 / 5 | `docs/USABILITY.md` |

## 6. Design decisions and trade-offs

1. **Gates separate from the score.** A dealbreaker is never averaged away. Cost: a wrong gate hides a good job.
2. **UNKNOWN is a question, never a block.** Fewer false exclusions. Cost: more jobs to look at.
3. **Weighted formula over a trained model.** No trained model beat it on our labels and it is explainable.
   Cost: hand-set weights, no per-user learning (Phase 2).
4. **Strong precision before recall.** The feed must not call a job strong when it is not. Cost: recall 0.636.
5. **The LLM extracts and converses; it never gates or scores.** Deterministic matching, cheap rescoring.
   Cost: matching is only as good as the extracted fields.
6. **The user confirms every CV fact.** No hallucinated fact reaches matching. Cost: friction at first use.
7. **Redact before any model call.** Less personal data leaves the server. Cost: heuristic, can miss a name.
8. **One provider interface with a fake default.** Tests and CI run offline with no key. Cost: the fake's
   scores say nothing about model quality.
9. **Prompted JSON instead of native tool calling.** Works on every provider, even a CLI. Cost: one retry on
   bad JSON and no parallel tool calls.
10. **Write tools only propose.** A prompt injection cannot change data. Cost: one extra click.
11. **Sources from tool results, plus a fixed no-match sentence.** Citations cannot be invented. Cost: some
    answerable questions return "not found" near the floor.
12. **PostgreSQL + pgvector, not a vector database.** One query for tenancy and similarity. Cost: exact scan.
13. **Fetch whole boards politely and filter locally.** Respects the boards. Cost: only four ATS platforms.
14. **Limits and caches in process memory, scheduler in the API.** One container is enough for a demo. Cost: it
    does not scale past one container (Phase 3 fixes it).
15. **Bedrock with an instance role on demo day.** No key on a public box, and the redaction pass stays in
    Canada. Cost: Nova Micro extracts worse than Haiku on our set (must-skill F1 0.76 to 0.81 vs 0.991).

## 7. Risks, harms, limits and what is next

| Risk or limit | Impact | What we built against it |
|---|---|---|
| **A wrong FAIL gate hides a fitting job** (the named main risk) | a career changer never sees it; 4 of 27 relevant TEST pairs were hidden | every FAIL quotes the posting; UNKNOWN never blocks; the rate is measured; "include blocked" shows them |
| A score read as a hiring chance | false confidence or discouragement | "fit, not a hiring probability" on every detail view; no protected attributes in the features |
| Low recall on a real search | the rules found 4 of the 12 jobs a real job seeker picked | direction fit, suggested roles, the opt-in AI re-rank (`docs/slides/NUMBERS.md`, slide 6) |
| Few labels, synthetic personas | thresholds tuned on DEV did not beat the shipped ones on TEST | thresholds unchanged; more labels are the next step |
| Assistant not always grounded | 11 of 12 answers grounded with v4 on Haiku; list-wide counts stay unsupported | sources shown next to every answer; writes need Approve |
| Redaction is a heuristic | a name can get through | preview before upload; optional LLM second pass; logs never hold CV text |
| Prompt injection in posting text | the model could be told to act | data tags, escaping, propose-only writes, 24-case suite |
| Fake embedder has no meaning | dense scores and RAG are weak offline | fastembed or Titan in the demo |
| Board coverage and the Canada filter | missing employers; odd locations dropped | 84 more boards ready; `skipped_non_canada` counted per run |
| Single VM, in-memory limits, no backups | not production | `docs/CLOUD_PLAN.md` |
| Public demo abuse or cost | someone burns the model budget | rate limits, quotas, signup caps, kill switch (#184) |

**Not verified on a real model:** matching on real embeddings at scale, `judge_agreement` on the team's labels,
and X19 (cache) with a real provider.

**Phases** (`docs/PLAN.md`): 1 = this deliverable (Radar, Check a job, Assistant, Applications, Lab, deploy).
2 = tailored CV and application prep, per-user learned ranker, salary estimates, auto-apply only on permitted
portals and always with approval. 3 = cloud workers and a hosted multi-user service. 4 = learning module and
market insights.

**Added on Dec 9 night:** #187 (`docs/AI_FAILURES.md`), #188 (`docs/RUBRIC_MAP.md`, assistant orientation in
`AGENTS.md`), #189 (Caddy serves the deck at `/slides` on EC2, Local / EC2 switch on the demo slide, `reserve-ip`).
**Added on Dec 10:** #191 (generated architecture graph and diagram), #192 (the measured Monitoring page and one
admin rule from `ADMIN_EMAILS`), #193 (demo fixes). **Still in progress:** a daily local ingest that keeps growing
the laptop database; check `git log` on `main` for whether it landed.

## 8. If asked

| # | Question | Short answer | Point at |
|---|---|---|---|
| 1 | Where is the ML model? | The ranker: gates + a weighted formula over six categories, evaluated against trained models (logistic regression, random forest and others). The formula ships because none beat it | `ml/score.py`, `evals/reports/model_zoo.md` |
| 2 | Did you train anything? | Yes: logistic regression (`ml/train.py`) and the model zoo and X25 models. They are evaluated, not shipped; `ACTIVE_SCORER=weighted` | `ml/train.py`, `evals/reports/X25.md` |
| 3 | Why 0.70? | A threshold sweep; with three or fewer must-haves, 0.70 coverage means all of them. Calibrating on human DEV did not beat it on TEST | `ml/score.py`, `docs/EXPERIMENTS.md` "Threshold sweep" |
| 4 | Precision and recall? | Human TEST (151 pairs): Strong precision 0.875, recall 0.636, accuracy 0.914 vs 0.821 majority baseline | `evals/reports/confusion_matrix.md` |
| 5 | Where does the model fail? | Gates hide 4 of 27 relevant pairs; one false Strong with an open licence question; related professions land at weak | README, "Error analysis" |
| 6 | Is the data real? | Demo people and the 40-posting catalog are synthetic; boards are real; labels are by the team on synthetic personas | `data/fixtures/`, `data/labels/README.md` |
| 7 | Which LLM? | Whatever `.env` names. Measured: Claude Haiku and Sonnet, Nova Micro, Ergo, local qwen3. Demo day: Bedrock | `ai/llm.py:make_provider` |
| 8 | Why Haiku over Sonnet? | Same tool accuracy, one answer apart out of 18, about 13x cheaper (USD 0.07 vs 0.91) | `docs/EXPERIMENTS.md` "Results: real models" |
| 9 | What stops hallucinations? | JSON validated by Pydantic with one retry; sources only from tool results; a no-match floor; user-confirmed facts | `ai/llm.py:complete_json`, `ai/agent.py:ask` |
| 10 | What is the RAG part? | Postings chunked (700 / 120), embedded, searched with pgvector cosine filtered to what the user may see | `ai/rag.py:vector_search` |
| 11 | Is it really an agent? | One loop: the model picks one of 5 tools, sees the result, repeats up to 4 times, then answers with sources | `ai/agent.py`, `prompts/agent_system.v4.md` |
| 12 | Can the agent change my data? | No. `update_application` only proposes; the write happens in `/v1/agent/approve`, once | `ai/agent.py:_approve` |
| 13 | Prompt injection? | Tool output is escaped data inside tags, the user id comes from the token, writes need Approve; 24 attack cases | `data/fixtures/injection_cases.yaml` |
| 14 | How do you protect the CV? | Regex + name rules before any model; optional LLM pass for names; preview endpoint; nothing personal in logs | `ai/redact.py`, `POST /v1/cv/redact-preview` |
| 15 | How are users isolated? | Every route depends on `current_user`; one visibility rule in SQL; tools get the user from the token | `backend/app/auth.py`, `ai/rag.py:visible_clause` |
| 16 | Why not ChromaDB or LangChain? | One database for rows and vectors; a plain loop the team can explain and any provider can run | `docs/ARCHITECTURE.md` |
| 17 | How do you know a change helped? | Eval suites with history, before/after tables in PRs, MLflow, the Lab page | `evals/run.py`, `docs/EXPERIMENTS.md` |
| 18 | What does it cost? | Demo day about USD 0.09 to 0.12; 173 real postings about USD 0.21 on Haiku; Phase 3 about USD 100 to 135 a month (planned) | `docs/slides/NUMBERS.md`, `docs/CLOUD_PLAN.md` |
| 19 | What happens when a board or the LLM fails? | A failed fetch never marks postings gone and sends a Slack alert; a posting that fails extraction rolls back alone and is retried; the agent returns the safe no-match answer | `ingest/lifecycle.py`, `ingest/pipeline.py`, `ai/agent.py` |
| 20 | What would you do next? | More human labels, a per-user learned ranker, more sources, queue-based workers on AWS | `docs/PLAN.md`, `docs/CLOUD_PLAN.md` |
| 21 | What is the biggest weakness? | Recall: good jobs get hidden by gates or land at weak, and coverage is limited to four ATS platforms | `evals/reports/confusion_matrix.md`, `docs/KNOWN_ISSUES.md` |
| 22 | How was AI used to build it? | Declared per PR in `AI_USE.md`; failures we caught are in `docs/AI_FAILURES.md`; commits are authored by people | `AI_USE.md`, `docs/AI_FAILURES.md` |
