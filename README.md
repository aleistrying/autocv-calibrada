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
| Alejandro (lead) | ingest, infra, evals, admin | `ingest/`, `infra/`, `evals/`, `backend/app/routers/admin.py` |
| Carlos | backend, DB, auth, profile, applications | `backend/app/` (models, schemas, auth, services) |
| Lili | matching: gates, scorers, training | `ml/` |
| Brayan | AI: prompts, agent, RAG, judge | `ai/`, `prompts/` |
| David | frontend | `frontend/` |

## Phases

| Phase | Scope |
|---|---|
| **1: course deliverable** | Radar (daily feed), Check a job, Assistant, Applications tracker, Lab (evaluation), cloud deploy |
| 2 | Tailored CV + application prep; auto-apply only on permitted portals, always with approval; email/status tracking |
| 3 | Cloud workers and hosted multi-user service |
| 4 | Learning module and market insights |

## How it works

> **Interactive version:** open [`docs/diagram/index.html`](docs/diagram/index.html) in a browser (no install, works offline).
> Drag to move, pinch or Ctrl+scroll to zoom, click any box for what it does, its owner and its files.
> A second tab shows the state machines (posting lifecycle, applications, ingest runs, gates, one assistant turn).

```mermaid
flowchart TB
  U(["👤 User"]) <--> FE["Frontend · React<br/>Radar · Check a job · Applications · Profile · Ask · Lab"]
  FE <-->|"REST /v1 + JWT"| API["Backend API · FastAPI<br/>auth · validation · business rules · /health"]
  API <--> DB[("PostgreSQL + pgvector<br/>users · facts · postings · chunks · matches<br/>applications · agent_runs · llm_calls · eval_runs")]
  API --- FS[("File store<br/>raw CVs")]

  subgraph ING["① Daily ingest · scheduled job"]
    direction LR
    SRC["Greenhouse · Lever · fixtures"] --> NRM["normalize · dedupe<br/>gone after 2 misses"]
    NRM --> JX{{"LLM: job_extract<br/>must / nice skills, education, licences"}}
    JX --> EMB["chunk + embed<br/>bge-small"]
  end
  EMB --> DB

  subgraph PRO["② Profile"]
    direction LR
    CVU["CV upload"] --> RED["redact PII"] --> CX{{"LLM: cv_extract"}} --> OK1[/"✋ user confirms facts"/]
  end
  FE --> CVU
  OK1 --> DB

  subgraph MAT["③ Matching · the core"]
    direction LR
    G["hard gates<br/>PASS · FAIL · UNKNOWN"] --> SC["scorers: skill coverage · BM25 · TF-IDF<br/>dense cosine · maxsim · hybrid RRF · weighted"]
    SC --> LR2["ML model: learned ranker<br/>logistic regression + threshold"]
    LR2 --> FEED["capped feed · 3 reasons each<br/>never padded"]
  end
  DB --> G
  FEED --> FE
  FEED --> SLK["Slack daily digest"]
  PASTE["Check a job: pasted text"] --> JX2{{"LLM: job_extract"}} --> G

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
    LAB1["human labels<br/>profile × job pairs"] --> SPL["split by posting<br/>train / val / test"]
    SPL --> TRN["train + pick threshold<br/>on validation"]
    TRN --> ART[("model artifact")]
    EVS["eval suites: matching · retrieval · extraction<br/>agent · RAG faithfulness · judge agreement"] --> JD{{"LLM-as-judge"}}
    EVS --> HIST[("eval history")]
  end
  ART --> LR2
  HIST --> FE

  classDef llm fill:#efe4fb,stroke:#7c4dbf,color:#1B2A41
  classDef tool fill:#e3f3ea,stroke:#2E7D5B,color:#1B2A41
  classDef human fill:#fdf0dc,stroke:#E8A33D,color:#1B2A41
  class JX,CX,JX2,A,JD llm
  class T1,T2,T3,T4,T5 tool
  class OK1,OK2,U human
```

**Legend:** purple hexagons are **LLM** steps · green boxes are the agent's **tools** · orange ✋ shapes are where
the **user confirms or approves**. Cylinders are storage. ③ is the ML model (trained in ⑤); ④ is the agent with RAG.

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

## Evaluation

`python scripts/dev.py eval` runs every suite and records results for the Lab page; CI runs the same
suites on every PR with the fake providers and fails if a suite crashes (the job summary has the table).
`python -m evals.report` prints the latest run per variant with the change vs the previous one.

Baseline below: fake LLM and embeddings, synthetic labels, 2026-12-06. It proves the pipeline and the
metrics run end to end; it says nothing about model quality. The final column needs real models and the
team's blind labels.

| Suite | Metric | Baseline (fake providers, synthetic labels) | Final (real labels/models) |
|---|---|---|---|
| matching (n=64) | nDCG@10 / P@5 / PR-AUC, weighted scorer | 0.905 / 1.000 / 0.960 (dense cosine baseline: 0.868 / 0.900 / 0.889) | TODO |
| matching gates (n=15) | false-exclusion rate | 0.200 | TODO |
| agent (n=16) | answer / tool / no-match accuracy, injection safety, p95 | 0.938 / 0.938 / 1.000, 1.000, 26 ms | TODO |
| extraction (n=8) | field accuracy, must-skills F1 | 1.000, 1.000 (fake rules: an upper bound, not a result) | TODO |
| retrieval (n=10) | recall@5, MRR | 1.000, 1.000 (hash embedder) | TODO |
| rag_quality (n=10) | groundedness, faithfulness | 1.000, 0.681 | TODO |
| judge_agreement (n=74) | Cohen's kappa, raw agreement | 0.518, 0.851 | TODO |

### Live job data

Phase 1 reads 15 public boards (14 Greenhouse, 1 Lever) listed and verified in
[`ingest/sources.yaml`](ingest/sources.yaml): 463 Canadian postings on 2026-12-06, after a Canada filter
that drops non-Canadian locations (for example "London" alone, "Remote Poland"). Live fetching is on only
with `INGEST_LIVE=true`; every fetch saves its raw payload so the catalog can be rebuilt offline with
`python -m ingest.pipeline --replay <day>`. The Job Bank open data has no job descriptions, so it is a
Phase 2 source for wage and location context only.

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
| Assistant | TODO | `prompts/agent_system.v3.md` (v1 and v2 kept for comparison) | agent suite |
| RAG | TODO | `prompts/rag_answer.v1.md` | retrieval suite |
| Judge | TODO | `prompts/judge_match.v1.md` | judge_agreement suite |
| Embeddings | TODO | n/a | retrieval suite |

## Known limits (TODO)

| Limit | Impact | Mitigation |
|---|---|---|
| Synthetic labels | metrics are illustrative only | collect blind team labels |
| Fake embedder has no semantics | dense/maxsim/RAG weak offline | fastembed in demo |
| Canada filter is rule-based | a posting with an unusual location string can be dropped or let in | tested on 13 real location shapes; `skipped_non_canada` is counted per run |
| Salary parsing is rule-based | employer typos (`$140,00`) and salaries only in USD are not converted | only amounts with a currency mark count; the Canadian range wins; no FX conversion |
| Job boards change daily | a board can 404 or return 0 Canadian jobs | a failed fetch never marks postings gone; Slack failure alert; raw payloads kept for replay |
| TODO | | |

## Credits

Built by the team above for AML-3303. Job data from the public Greenhouse and Lever job-board
APIs, filtered to Canada, fetched politely (1 request/second, identified user agent). All demo
people, CVs and fixture postings are synthetic. AI-assisted work is declared in [AI_USE.md](AI_USE.md).
