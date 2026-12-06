# Alejandro — lead, ingestion, evaluation platform, deployment, LLM layer

Read `docs/briefs/00-everyone.md` first.

**You own:** `ingest/`, `evals/` (framework, history, report), `infra/`, `scripts/`, `.github/`,
`backend/app/routers/admin.py` and `evals.py`, the README, and the shared contracts
`ingest/contracts.py` and `evals/contracts.py`.

**LLM layer (moved from Brayan's first brief on Dec 6).** Brayan now owns the AI assistant plus AI validation
and metrics; these items are yours:
- LLM providers (`ai/llm.py`: `ollama`, `openai_compat`, `cli`, cache, JSON retry, safe errors): done in #20
  (cache switch, safer errors, offline tests), #27 (native Ollama API with `num_ctx`) and #33
  (`openai_compat` without `response_format`/temperature, for Anthropic's endpoint);
- extraction (`ai/extract.py`, `prompts/cv_extract.*`, `prompts/job_extract.*`): v1 → v3 with the 10 postings
  + 5 CVs eval in #24, `cv_extract` v4 in #34;
- redaction (`ai/redact.py`), embeddings (`ai/embeddings.py`) and the prompt loader (`ai/prompts.py`): in the
  skeleton, no follow-up PR yet;
- the provider and embedding parts of the shared contract `ai/contracts.py`;
- experiments X04, X05 (embeddings) and X10 (extraction prompt versions);
- tests: provider JSON retry → error, think-tag stripping, redaction.

## Setup items
- Done (Dec 3): skeleton committed, GitHub repo created, teammates invited, briefs sent. Branch protection on
  `main` is not available for a private repo on the free plan, so "PRs only, CI green" is kept by convention.
- **Open:** create the Google OAuth client ID (Web; authorized JS origins `http://localhost:5173` and later the
  deployed URL) and share the **client ID** (not a secret) in the group chat.
- **Open:** create the Slack incoming webhook for our channel; anyone can use their own webhook in their `.env`.

## Phase 1 work, in order
1. **Live sources** (Done, #10): verify 10–15 Greenhouse/Lever boards with Canadian postings, list them in
   `ingest/sources.yaml`, run polite fetches, and save the raw payloads for rebuilds. Check the Job Bank open-data CSV
   columns: if it has no descriptions, it's a Phase 2 source for wage/location context only.
2. **Lifecycle + pipeline** (Done, #11; repost lineage and the 2-miss rule were already tested): normalization
   edge cases (salary ranges, "remote in Canada", French postings), repost lineage, 2-miss rule, and a pipeline
   that is idempotent end to end. The qwen3:8b-seeded demo DB was dropped (qwen3:8b timed out on the GPU); a
   seed extracted by the evaluation model is decided at deploy time.
3. **Scheduler + Slack** (Done, #12, Block Kit digest #35; the webhook is still open): daily ingest → rescore → digest; a failure alert; "Run now" in the UI.
4. **Evaluation platform** (Done, #14, #15, MLflow for every command #44): make `scripts/dev.py eval` the one command that runs every suite and
   records history; a CI job that runs the evals with the fake provider and fails if a suite crashes; the
   Lab API; `python -m evals.report` for terminal tables. The PR rule (paste before/after eval tables) is
   yours to enforce.
5. **Cloud deployment — Phase 1 deliverable (Open: no instance launched yet).** The Dockerfiles, full Compose (db, api, web, Caddy, optional
   ollama profile) and `infra/deploy/README.md` runbook come with the skeleton. **Fri Dec 4:** first deploy
   of the skeleton to one EC2 instance in ca-central-1 (t3.small, Free Tier credits if your account has them,
   AWS Budget alarm on), HTTPS via `<ip>.sslip.io`, demo login on, synthetic data only. From then on,
   redeploy after merges with `git pull && docker compose up -d --build`. For the LLM there, use a free-tier
   key (`openai_compat`) or a small CPU model, plus a DB seeded once by a real model. Add the
   deployed origin to the Google OAuth client. Keep it up through Dec 10. Run a fresh-laptop test with a
   teammate following the README alone.
6. **Docs and delivery**: the README sections the course asks for and the workflow diagram (Done, #38), slides
   1/2/5, the contributions slide built from `gh pr list --author` (regenerate Wed Dec 9), the D2L submission
   (due **Wed Dec 9, 11:59 pm**; target 18:00).

## Tests you own (aim for 8+)
Dedupe, two-miss rule, failed fetch ≠ miss, salary parser cases, adapters on recorded payloads, scheduler
idempotency, Slack formatting, eval history write/read.


## Experiments you own (see `docs/EXPERIMENTS.md`)
X12 (model choice): run on Claude Haiku vs Sonnet, Haiku kept; the qwen3 sizes in the registry are not run.
X19 (cache): run on the fake provider (#37); the real-model timing is open. Done: the CI eval job, MLflow
logging for every eval command (#44), tracing through `llm_calls`, the human agreement eval (#36, #42) and the
model zoo (#44).

## Phase 2+ (after Dec 10)
More sources (Job Bank, Adzuna), worker queue and isolated browser containers for auto-apply, cloud
adapters (S3, managed Postgres, queue), per-user schedules and budgets.
From the LLM items above: application-question answering from confirmed facts, a Playwright mock portal
and form filling with pause/approve, email status classification.
