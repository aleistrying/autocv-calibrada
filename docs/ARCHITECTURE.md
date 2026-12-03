# Architecture

One Python process (FastAPI) holds all domain code; the React app talks to it over `/v1`. The
same code runs on a laptop (SQLite, fake providers) and on the server (PostgreSQL + pgvector,
real providers) — only `.env` changes.

```
browser ──> Caddy ──> web (static React build)
               └────> api (FastAPI) ──> PostgreSQL + pgvector  (or SQLite without Docker)
                        ├─ ai/      LLM provider (fake | ollama | openai_compat | cli), embeddings, agent, RAG
                        ├─ ml/      gates, scorers, learned model (ml/artifacts)
                        └─ ingest/  sources -> normalize -> dedupe -> extract -> embed -> lifecycle (APScheduler)
```

## Module map

| Package | Files | Responsibility |
|---|---|---|
| `backend/app` | `main.py` | app factory, CORS, error handlers, `ROUTERS` list, scheduler start |
| | `config.py` | every setting (`Settings`), read from env / `.env` |
| | `db.py` | engine, sessions, `Vector384` (pgvector or JSON), `UTCDateTime` |
| | `models.py`, `alembic/` | tables (CONTRACTS §3) and migrations |
| | `schemas.py` | request/response models (CONTRACTS §5) |
| | `auth.py` | JWT, `current_user`, Google ID-token check, demo users |
| | `errors.py` | `AppError` -> `{code, message, trace_id}`, `X-Trace-Id` header |
| | `routers/*.py` | thin HTTP layer: parse, call a service, return a schema |
| | `services/jobs.py` | ProfileView/PostingView builders, match cache, feed, private analyses |
| | `services/profile.py` | preferences, facts, CV upload -> text -> redaction -> extraction |
| | `services/applications.py` | tracker with transition rules + event log |
| | `services/demo_data.py` | Ana/Ben + fixture catalog seeding, sample CV rendering |
| `ingest` | `contracts.py` | `RawPosting`, `SourceAdapter`, `Requirements`, `NormalizedPosting` |
| | `sources/{fixture,greenhouse,lever}.py`, `sources/http.py` | adapters; polite HTTP (1 req/s, 10 s, UA) |
| | `normalize.py`, `dedupe.py`, `lifecycle.py` | HTML->text, location/mode/salary; content-hash dedupe + reposts; 2 misses -> gone |
| | `pipeline.py`, `scheduler.py`, `alerts/slack.py` | orchestration + CLI; daily job; digest |
| `ml` | `contracts.py` | `Gate`, `MatchResult`, `ProfileView`, `PostingView`, `Scorer` |
| | `gates.py` | PASS / FAIL / UNKNOWN per requirement |
| | `scorers.py` | skill_coverage, jaccard, tfidf_cosine, bm25, dense_cosine, maxsim, hybrid_rrf, weighted |
| | `features.py`, `train.py` | learned scorer features; LogisticRegression training -> `artifacts/learned_v1.joblib` |
| | `score.py` | runs gates + all scorers, picks the active one, labels, reasons, explanations |
| | `gaps.py`, `taxonomy.py`, `fixture_views.py` | skill gaps; alias -> canonical skills; DB-free views for evals |
| `ai` | `contracts.py` | `LLMRequest/Response`, `AgentAnswer`, `TOOLS`, `NO_MATCH_TEXT` |
| | `llm.py`, `fake_llm.py`, `prompts.py` | providers + cache + JSON validation/retry + logging; deterministic fake; prompt loader |
| | `redact.py`, `extract.py` | PII removal; CV facts and job requirements |
| | `embeddings.py`, `rag.py` | fake/fastembed; chunking, scoped vector search, RAG answer |
| | `tools.py`, `agent.py`, `judge.py` | five tools; the tool loop + approve; LLM-as-judge |
| `evals` | `contracts.py`, `history.py`, `run.py`, `report.py`, `suites/`, `sandbox.py`, `datasets/` | suites -> `EvalRun` -> `history/runs.jsonl` + `eval_runs` |
| `frontend/src` | `api/`, `design/tokens.ts`, `components/`, `pages/` | typed client, tokens, UI |
| `infra` | `docker-compose.yml`, `Dockerfile.*`, `Caddyfile*`, `deploy/` | containers, proxy, runbook |

## Request flows

**Feed** `GET /v1/jobs/feed` → `services.jobs.get_feed` → `rescore_user` (recomputes `matches`
only if the profile hash or catalog changed) → filter public active postings → drop FAIL
(unless `include_blocked`) → keep only `strong`/`possible` → sort → cap at `feed_cap`.
`checked_count` counts every posting considered; the feed is never padded with weak jobs.

**Scoring** `ml.score.score_many(profile, candidates)`: gates (`ml/gates.py`) → every scorer
(corpus scorers fitted on the candidate set) → active scorer (`learned` if its artifact exists,
else `weighted`) → label = thresholds + must-skill floor → 3 reasons + 3 explanations.

**CV upload** `POST /v1/profile/cv` → validate type/size/empty/pages → store under
`FILE_STORE_DIR/<user>` → text (pypdf / python-docx) → `ai.redact` → `cv_extract` prompt →
unconfirmed facts. Only confirmed, unexpired facts reach matching.

**Check a job** `POST /v1/analyze` → posting with `scope=private, owner_user_id=me` → `job_extract`
→ chunks for the owner's RAG → score in the context of the user's catalog. Private postings never
appear in the feed or in anyone else's search: the scope filter is in the SQL query, before ranking.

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
fixtures ───┴─> RawPosting ─> NormalizedPosting ─> postings (+requirements JSON) ─> posting_chunks (Vector384)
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
| LLM / agent shapes | `ai/contracts.py`, prompt headers in `prompts/` | Brayan |
| Eval record | `evals/contracts.py` | Alejandro |
| Design tokens | `frontend/src/design/tokens.ts` | David |
| Prose description of all of the above | `docs/CONTRACTS.md` | everyone, same PR as the code change |
