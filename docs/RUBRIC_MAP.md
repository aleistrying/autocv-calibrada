# Rubric map: course requirement -> where it is in this repo

One table. Every pointer was checked against `main` on Dec 9. "Slide" numbers are the 12-slide deck in
[docs/slides/](slides/). Status is **Done** unless marked **Partial** or **In progress**.

## The 9 required components

| # | Requirement | Where | Evidence (one line) | Status |
|---|---|---|---|---|
| 1 | Frontend, 3+ screens calling the API | `frontend/src/pages/` (Radar, CheckJob, Applications, Profile, Lab), assistant sheet; README "Screens"; slide 4 | 6 screens on `/v1` via `src/api/client.ts`; Playwright specs in `tests/e2e/`; PRs #6-#9, #50, #51, #63 | Done |
| 2 | Backend API, 5+ endpoints, validation, clear errors | `backend/app/routers/`, `backend/app/errors.py`; docs/CONTRACTS.md; slide 9 | 37 `/v1` routes; errors are `{code, message, trace_id}`; bad input gives 4xx never 500 (#111, #122); tests `tests/integration/test_input_hardening.py` | Done |
| 3 | Database + explainable schema | `backend/app/models.py`, `backend/alembic/`; [docs/diagrams/schema.md](diagrams/schema.md); README "Data model" | Postgres + pgvector (SQLite on a laptop); schema drawn incl. operational tables (#99, #129) | Done |
| 4 | ML model: cleaning, baseline, train/test, metric, threshold | `ml/` (gates, scorers, score, train); README "Evaluation"; [docs/EXPERIMENTS.md](EXPERIMENTS.md); `evals/reports/` | Weighted formula is the baseline; human-labelled DEV/TEST split, threshold sweep (Strong 0.70, Possible 0.45), macro-F1; PRs #5, #13, #76, #97, #145, #152; slides 5, 7 | Done |
| 5a | LLM: prompts in files, 3+ versions | `prompts/` + `prompts/CHANGELOG.md` | `agent_system` v1-v4, `cv_extract` v1-v6, `job_extract` v1-v4, each scored before/after (#21, #26, #81, #90) | Done |
| 5b | Agent picks between 2+ tools, shows which and why | `ai/agent.py`, `ai/tools.py`; README "AI components"; slide 6 | One agent, at most 4 steps, 5 tools; the UI shows tool chips with a "why" (`AssistantSheet.tsx`) | Done |
| 5c | Fixed output format + "no match" rule | `prompts/agent_system.v4.md`, `ai/contracts.py` (`AgentAnswer`) | Fixed sections incl. Citations; answers "I couldn't find that" when retrieval is below `RAG_MIN_SCORE` | Done |
| 6 | RAG with a visible source per answer | `ai/rag.py`, `prompts/rag_answer.v1.md`; `evals/suites/rag_quality.py` | Vector search scoped to the user; floor 0.60 chosen by sweep X06 (#89); sources shown next to every answer | Done |
| 7 | Alerts / automation (Slack or scheduler) | `ingest/scheduler.py`, `ingest/alerts/slack.py`, `ingest/pipeline.py` | Daily ingest at 08:00 UTC, failure alert, Block Kit digest (#12, #35, #175); slide 3 | Done |
| 8 | Runs locally from README | README "Quick start"; [docs/SETUP.md](SETUP.md); `scripts/dev.py`, `Makefile` | One-command setup; `python scripts/dev.py up-pg` for the Postgres stack (#85) | Done |
| 9 | Git, tests, no secrets | `tests/` (unit, integration, e2e), `.github/workflows/ci.yml`, `.env.example` | about 2,185 pytest tests (full run, Dec 9), CI on every PR, `.env` ignored, fake values only; branches + PRs from all five members (see below) | Done |

## The three graded must-haves

| Must-have | Where | Evidence | Status |
|---|---|---|---|
| **Evaluation** (ML) | README "Evaluation", "Error analysis: confusion matrix"; `evals/reports/confusion_matrix.md`; slides 5, 7 | Baseline vs models (`evals/reports/model_zoo.md`), train/test, threshold, where it fails; #163, #145 | Done |
| **Evaluation** (agent) | README "The agent's two worst failures, and the fix"; `evals/suites/agent.py`; `data/fixtures/agent_questions.yaml` | 18 test questions, answer and tool accuracy, 23 injection cases (#19, #53); two worst failures + fixes (#21, #102) | Done |
| **Explainability** | README "Explainability", "SHAP", "Three predictions, explained", "Where the explanations can mislead"; `ml/reports/shap/`, `evals/explain_shap.py`; slides 5, 6 | SHAP for the trained models and the weighted formula (#164); 3 reasons per job quoting the posting; UI shows tool, why, sources | Done |
| **Workflow diagram** | README "How it works" (mermaid), "How the parts connect"; `docs/diagram/index.html` (interactive); `docs/screenshots/architecture-diagram.png`; slide 3 | User -> frontend -> API -> DB -> ML -> LLM/agent -> tools -> response; LLM steps and Approve marked (#2, #160, #163, #172) | Done |

## Repo checklist and engineering rules

| Requirement | Where | Evidence | Status |
|---|---|---|---|
| README sections (summary, screenshot, 3-min video, team, diagram, run, data, evaluation, explainability, AI, limits, credits) | `README.md` | All present; backup demo video is `docs/slides/media/demo-ana.mp4` (2 min 21 s, local file, not a hosted link) | Done / **Partial** (no hosted 3-min link) |
| `prompts/`, tests + CI, setup files, data sample | `prompts/`, `tests/`, `.github/workflows/ci.yml`, `requirements*.txt`, `data/fixtures/` | Synthetic fixtures only; no real CVs | Done |
| `AI_USE.md`: tools used + a case where AI was wrong | [AI_USE.md](../AI_USE.md) (a "what went wrong" column per row) | One row per AI-assisted change; five verified cases are written up in `docs/AI_FAILURES.md` once PR #187 merges | Done / **In progress** (write-up) |
| Every student has commits + a reviewed PR | `docs/slides/contributions.md` (regenerated from `gh pr list`), slide 12 | Counts per person and the review gap are stated honestly there | Done |
| Secrets in env, logs, `/health`, UI shows source/confidence | `.env.example`, `backend/app/routers/health.py`, [docs/OBSERVABILITY.md](OBSERVABILITY.md) | JSON logs with trace ids and a redaction guard (#109); `/health` route | Done |
| One harm risk + fix | README "Known limits" (first two rows) | Wrong "blocked" gate hides a fitting job: gates quote the posting, UNKNOWN never blocks; score is "fit, not a hiring probability" | Done |
| Responsible use / privacy | README "Privacy check"; `ai/redact.py`; slide 8 | CV redacted before any model call; 79% removed on an independent set (98% on the tuning bench is optimistic) | Done |
| Usability | README "Usability check"; [docs/USABILITY.md](USABILITY.md) | 5 sessions outside the team (#131); one finding fixed (#156) | Done |

## Bonus (up to 3)

| Bonus | Where | Status |
|---|---|---|
| Cloud public link | [docs/CLOUD_PLAN.md](CLOUD_PLAN.md), `infra/deploy/`, `render.yaml`; slide 9 | Demo day runs live on AWS EC2 (ca-central-1) with Bedrock; not a permanent public site (#166, #171, #177) |
| Docker | `infra/Dockerfile.api`, `Dockerfile.web`, `docker-compose.yml`; README "Run the production stack locally" | Done |
| Measured monitoring view | `/monitoring` page (`frontend/src/pages/Monitoring.tsx`), `GET /v1/admin/metrics` (`backend/app/services/monitoring.py`, `backend/app/metrics.py`); README "Monitoring" | Done: admins only (`ADMIN_EMAILS`); every number measured with its window and how-measured tooltip; tests in `tests/integration/test_admin_metrics.py`. Also the Lab and MLflow for every eval (#167) |
| AI-failure write-up | `docs/AI_FAILURES.md` | **In progress**: open PR #187, not on `main` yet |

## Who built what

Area owners are in the README "Team" table; the per-person PR counts are in `docs/slides/contributions.md`.
Some code in every area was built with AI agents (declared in `AI_USE.md`).
