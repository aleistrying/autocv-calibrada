# AutoCV Calibrada

A job-matching web app for Canadian job seekers. It reads your CV (you confirm every extracted
fact), checks public job boards every day, and shows only the jobs that genuinely fit, with hard
requirements checked separately and three plain-language reasons for every match. An assistant
answers questions about your jobs, always showing which tool it used and its sources, and never
changes anything without your approval.

> Course project for AML-3303 (Software Tools and Emerging Technologies), final demo December 10.

## Team

| Name | Area | Owns |
|---|---|---|
| _TODO_ | ingest, infra, evals, admin | `ingest/`, `infra/`, `evals/`, `backend/app/routers/admin.py` |
| _TODO_ | backend, DB, auth, profile, applications | `backend/app/` (models, schemas, auth, services) |
| _TODO_ | matching: gates, scorers, training | `ml/` |
| _TODO_ | AI: prompts, agent, RAG, judge | `ai/`, `prompts/` |
| _TODO_ | frontend | `frontend/` |

## Phases

| Phase | Scope |
|---|---|
| **1: course deliverable** | Radar (daily feed), Check a job, Assistant, Applications tracker, Lab (evaluation), cloud deploy |
| 2 | Tailored CV + application prep; auto-apply only on permitted portals, always with approval; email/status tracking |
| 3 | Cloud workers and hosted multi-user service |
| 4 | Learning module and market insights |

## How it works

```mermaid
flowchart LR
  subgraph Ingest["Daily ingest (APScheduler)"]
    S[Greenhouse / Lever / fixtures] --> N[normalize + dedupe + lifecycle]
    N --> JX{{"LLM: job_extract<br/>(cached by content hash)"}}
    JX --> E[chunk + embed]
  end
  CV[CV upload] --> R[redact PII] --> CX{{"LLM: cv_extract"}} --> C[/"user confirms facts"/]
  C --> M
  E --> M[gates PASS/FAIL/UNKNOWN<br/>+ all scorers]
  M --> F[Radar feed: capped, never padded]
  M --> SL[Slack digest]
  P[Check a job: pasted text] --> JX2{{"LLM: job_extract"}} --> M2[private score]
  Q[Question] --> A{{"LLM: agent_system"}}
  A -->|tool| T1[search_jobs]
  A -->|tool| T2[explain_match]
  A -->|tool| T3[search_postings: RAG]
  A -->|tool| T4[skill_gaps]
  A -->|tool| T5[update_application]
  T5 --> AP[/"user clicks Approve"/] --> APP[Applications]
  A --> ANS[answer + tool chips + sources]
  EV[evals: matching, agent, extraction, retrieval, judge] --> LAB[Lab page]
```

Hexagons are LLM steps; parallelograms are the user's confirmation and approval steps.

## Quick start

**With Docker (primary):** needs Docker Desktop or Docker Engine.

```bash
git clone <repo> && cd autocv-calibrada
python scripts/dev.py up          # copies .env.example -> .env, builds, starts db + api + web + caddy
# open http://localhost  -> "Continue as Ana (demo)"
python scripts/dev.py down        # stop (data is kept in Docker volumes)
```

**Without Docker (SQLite fallback):** needs Python 3.12 and Node 22.

```bash
python scripts/dev.py setup       # .venv, pip, npm ci, .env
python scripts/dev.py db          # migrations + demo users + fixture catalog
python scripts/dev.py dev         # API :8000 + web :5173 -> open http://localhost:5173
```

Other commands: `doctor`, `test`, `eval`, `train`, `logs`. Everything runs offline with the
`fake` LLM and embeddings; see [docs/SETUP.md](docs/SETUP.md) to use Ollama, an API key, or a CLI.

## Deploy

One small cloud VM with Docker Compose, Caddy and automatic HTTPS via `sslip.io`. Step by step,
including the budget alarm and the free Oracle ARM alternative: [infra/deploy/README.md](infra/deploy/README.md).

## How the parts connect

| Part | Code | Talks to | Contract |
|---|---|---|---|
| API | `backend/app/main.py`, `routers/` | services, `ai`, `ml`, `ingest` | `backend/app/schemas.py`, docs/CONTRACTS.md §5 |
| Database | `backend/app/models.py`, `backend/alembic/` | SQLite or PostgreSQL + pgvector | CONTRACTS §3 |
| Ingest | `ingest/pipeline.py` | job boards, `ai.extract`, `ai.rag`, `services.jobs.rescore_all` | `ingest/contracts.py` |
| Matching | `ml/score.py`, `ml/gates.py`, `ml/scorers.py` | pure functions on `ProfileView`/`PostingView` | `ml/contracts.py` |
| AI | `ai/llm.py`, `ai/agent.py`, `ai/rag.py`, `prompts/` | LLM provider, embeddings, tools -> services | `ai/contracts.py`, CONTRACTS §7 |
| Evals | `evals/run.py`, `evals/suites/` | fixtures, sandbox DB, `evals/history/runs.jsonl` | `evals/contracts.py` |
| Frontend | `frontend/src/` | `/v1` via `src/api/client.ts` | `src/api/types.ts`, `src/design/tokens.ts` |
| Infra | `infra/` | Caddy -> web + api, Postgres | `infra/docker-compose.yml` |

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Expected problems: [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

## Evaluation (TODO: team fills with real numbers)

`python scripts/dev.py eval` runs every suite and records results for the Lab page.

| Suite | Metric | Baseline (fake providers, synthetic labels) | Final (real labels/models) |
|---|---|---|---|
| matching | nDCG@10 / P@5 / PR-AUC per scorer | see `python -m evals.report` | TODO |
| matching | false-exclusion rate per profession | TODO | TODO |
| agent | answer / tool / no-match accuracy, p95 latency | TODO | TODO |
| extraction | field accuracy | TODO | TODO |
| retrieval | recall@5, MRR | TODO | TODO |
| judge_agreement | Cohen's kappa | TODO | TODO |

## Explainability (TODO)

| Question a user asks | Where the answer comes from | Status |
|---|---|---|
| Why is this job here? | 3 reasons (`ml/score.py:build_reasons`) with posting quotes | TODO |
| Why is this job blocked? | gates with reason + quote (`ml/gates.py`) | TODO |
| What moved the score? | top-3 explanations (weights or LR coefficients) | TODO |
| Where did the assistant get that? | tool chips with "why" + sources | TODO |

## AI components (TODO)

| Component | Model / method | Prompt | Evaluated by |
|---|---|---|---|
| CV extraction | TODO | `prompts/cv_extract.v1.md` | TODO |
| Job extraction | TODO | `prompts/job_extract.v1.md` | extraction suite |
| Assistant | TODO | `prompts/agent_system.v1.md` | agent suite |
| RAG | TODO | `prompts/rag_answer.v1.md` | retrieval suite |
| Judge | TODO | `prompts/judge_match.v1.md` | judge_agreement suite |
| Embeddings | TODO | n/a | retrieval suite |

## Known limits (TODO)

| Limit | Impact | Mitigation |
|---|---|---|
| Synthetic labels | metrics are illustrative only | collect blind team labels |
| Fake embedder has no semantics | dense/maxsim/RAG weak offline | fastembed in demo |
| TODO | | |

## Credits

Built by the team above for AML-3303. Job data from the public Greenhouse and Lever job-board
APIs, filtered to Canada, fetched politely (1 request/second, identified user agent). All demo
people, CVs and fixture postings are synthetic. AI-assisted work is declared in [AI_USE.md](AI_USE.md).
