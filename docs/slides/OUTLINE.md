# Slide outline: final demo, Thu Dec 10

12 slides, 12 minutes. The live demo takes minutes 2 to 8 (David drives, `docs/briefs/david.md`), so
slides 1 and 2 must fit in the first two minutes and the rest are short. Owners follow the "Speaks on"
column of `docs/PLAN.md` §3 and the briefs. Every number below is already in the repo; `TBD` marks a
number that is not final yet, with the command or step that produces it.

Status as of 2026-12-06: slides 1, 2, 5 and 12 are filled in. The others are skeletons with the facts
the repo already has; each owner rewrites their own slide.

| # | Title | Owner | Time |
|---|---|---|---|
| 1 | The problem: job feeds padded with jobs that don't fit | Alejandro | 1 min |
| 2 | Architecture: one API, four parts, one evaluation loop | Alejandro | 1 min |
| 3 | Live demo | David (Brayan for the assistant part) | 6 min |
| 4 | Matching: hard gates first, then a score | Lili | 30 s |
| 5 | Deployment and daily automation | Alejandro | 30 s |
| 6 | Matching results: which scorer, which threshold | Lili | 30 s |
| 7 | Assistant: tools, RAG and the no-match rule | Brayan | 30 s |
| 8 | AI results: prompts, retrieval, judge | Brayan | 30 s |
| 9 | Backend and data model | Carlos | 30 s |
| 10 | Privacy and harm | Carlos | 30 s |
| 11 | UX choices: showing where every answer came from | David | 30 s |
| 12 | Contributions | Alejandro | 30 s |

---

## Slide 1: The problem: job feeds padded with jobs that don't fit

**Owner:** Alejandro

**On the slide**
- Job boards show everything; the job seeker filters by hand
- A mechanical engineer gets software jobs; a career changer gets hidden by keyword filters
- AutoCV Calibrada: a short daily feed of jobs that pass your hard requirements
- Three plain reasons per job, and "No strong matches today" instead of padding
- "Jobs that actually fit." Calibrada = "calibrated": the cut-off is set on labelled data

**Speaker notes**
Job boards rank by recency and keywords, so the seeker reads dozens of postings that were never a fit,
while a strict keyword filter hides jobs a career changer could actually get. We check hard requirements
(licence, education, location, work mode) separately from the score, and we show fewer jobs rather than
pad the feed. The name comes from the team (Carlos, Lili, Brayan, Alejandro, David) and from the idea:
the cut-off is calibrated on labelled pairs, not guessed.

**Evidence / figure**
- `docs/screenshots/radar-desktop.png` (the feed with reasons), optionally next to a plain job-board list
- Pitch and team name: `docs/PLAN.md` (top) and `README.md` intro

---

## Slide 2: Architecture: one API, four parts, one evaluation loop

**Owner:** Alejandro

**On the slide**
- React UI → FastAPI (`/v1`, JWT) → PostgreSQL + pgvector (SQLite fallback on a laptop)
- ① Daily ingest from 15 public boards ② CV → redacted → facts the user confirms
- ③ Matching: gates PASS / FAIL / UNKNOWN → scorers → capped feed ④ Assistant: 5 tools, max 4 steps
- ⑤ Every eval run recorded (`evals/history/runs.jsonl`) and charted in the Lab
- Same code on a laptop and in the cloud: only `.env` changes (fake, Ollama, API key or CLI provider)

**Speaker notes**
Everything is one Python process with plain modules: `ingest/`, `ml/`, `ai/` and `evals/`, behind a thin
FastAPI layer, and a React app that only talks to `/v1`. The purple steps in the diagram are the LLM
calls, the orange ones are where the user confirms or approves; nothing is written without one of them.
Tests and CI run with fake LLM and embedding providers, so nobody waits on a GPU or a key, and the same
eval suites run with a real model when we want real numbers.

**Evidence / figure**
- Diagram: the Mermaid chart in `README.md` ("How it works"), or a screenshot of `docs/diagram/index.html`
  (screenshot not taken yet; save it as `docs/screenshots/architecture-diagram.png`)
- Module map: `docs/ARCHITECTURE.md`
- Facts: 25 route handlers in `backend/app/routers/`; 5 agent tools in `ai/contracts.py` (`TOOLS`);
  15 boards in `ingest/sources.yaml`

---

## Slide 3: Live demo

**Owner:** David drives; Brayan narrates the assistant part (`docs/briefs/brayan.md`, "You present")

**On the slide**
- Public URL (TBD, see slide 5); local run and the 3-minute video as backups
- Journey: sign in as Ana → upload CV → confirm facts → Radar → Check a job → Assistant → Applications

**Speaker notes**
_David and Brayan fill this in after the rehearsal on Tue Dec 8._ The flow follows the e2e journey test.
The assistant moment shows a tool chip with the "why" and the sources, then a no-match answer, then a
write that waits for Approve.

**Evidence / figure**
- Live app; backup video link in `README.md` (TBD: recorded Tue Dec 8)
- Screens available now in `docs/screenshots/`: `login-*`, `radar-*`, `radar-drawer-*`, `check-job-*`,
  `profile-*`, `applications-*` (desktop and mobile-360)
- Tests behind the flow: `tests/e2e/journey.spec.ts`, `radar.spec.ts`, `check-job.spec.ts`,
  `profile-applications.spec.ts`

---

## Slide 4: Matching: hard gates first, then a score

**Owner:** Lili

**On the slide** (skeleton)
- Gates per requirement: PASS / FAIL / UNKNOWN; UNKNOWN is not FAIL ("Needs your answer")
- Every gate quotes the posting; "or equivalent experience" softens education
- Taxonomy of about 300 canonical skills with aliases (`data/taxonomy/skills.csv`)
- Phase 1 ranker: the `weighted` formula (skills/duties 40, experience 15, location 15, education 10,
  domain 10, preferences 10); deterministic and explainable

**Speaker notes**
_Lili writes these._ Facts to use: why cosine is only one signal (`docs/PLAN.md` §4), the gate logic in
`ml/gates.py`, and why the learned ranker moved to Phase 2 (it needs each user's own 👍/👎).

**Evidence / figure**
- `docs/screenshots/radar-drawer-desktop.png` (gates with quotes)
- `ml/gates.py`, `ml/score.py`, `tests/unit/test_gates.py`

---

## Slide 5: Deployment and daily automation

**Owner:** Alejandro

**On the slide**
- Docker Compose: db (Postgres + pgvector), api, web, Caddy; the same images locally and in the cloud
- One EC2 t3.small in ca-central-1, HTTPS through `<ip>.sslip.io`, AWS Budget alarm on
- Redeploy after every merge: `git pull && docker compose up -d --build`
- Daily job at 08:00 (`INGEST_CRON`): ingest → rescore → Slack digest of new strong matches only; failure alert
- CI on every PR: ruff, tests, and every eval suite with fake providers (fails if a suite crashes)

**Speaker notes**
The cloud runs exactly what we run on our laptops, so a merge reaches the demo URL with one command. The
daily job is idempotent: running it twice adds no duplicate postings and the digest never repeats a
match, which a test checks. On 2026-12-06 a live fetch gave 463 Canadian postings from 15 boards; every
raw payload is archived, so the catalog can be rebuilt offline with `--replay`. The cloud has no GPU, so
it uses a free-tier API key or a small CPU model.

**Evidence / figure**
- Public URL: **TBD**. No deployed URL is recorded in the repo yet; it comes from following
  `infra/deploy/README.md` and is shown with `curl -s https://<ip>.sslip.io/health`
- Which LLM the deployed app uses: **TBD** (`openai_compat` free tier or Ollama `qwen3:1.7b`, per
  `infra/deploy/README.md`); whether the cloud DB is seeded with qwen3:8b extractions: **TBD**
- Compose file: `infra/docker-compose.yml`; scheduler: `ingest/scheduler.py`; digest: `ingest/alerts/slack.py`
- Live boards and counts: header of `ingest/sources.yaml` (verified 2026-12-06)
- CI eval job: `.github/workflows/ci.yml`, screenshot of the job summary table from the latest run on `main`
- Optional screenshot: the Slack digest message (not taken yet)

---

## Slide 6: Matching results: which scorer, which threshold

**Owner:** Lili

**On the slide** (skeleton)
- X01: 8 scorers compared against the dense cosine baseline on the same labelled pairs
- Baseline run (fake providers, 64 synthetic pairs): weighted nDCG@10 0.905 vs dense cosine 0.868; PR-AUC 0.960 vs 0.889
- False-exclusion rate (relevant jobs blocked by a gate): 0.200 on 15 pairs
- Final numbers on the team's blind labels: TBD

**Speaker notes**
_Lili writes these._ Say plainly that the baseline uses synthetic labels and proves the pipeline, not
model quality. The blind labelling set has 400 pairs (480 assignments, 80 pairs labelled twice for
kappa), built by `data/labels/generate_*.py`.

**Evidence / figure**
- `evals/reports/X01.md`; `python -m evals.report`; `python scripts/dev.py exp --id X01`
- Final numbers: **TBD**, produced by `python scripts/dev.py eval` once the team's labels are merged into
  `data/labels/` (only `pairs_unlabelled.csv` and the synthetic `labels_sample.csv` are there today)
- Feed threshold chosen on validation: **TBD** (`feed_threshold` variant in the matching suite)

---

## Slide 7: Assistant: tools, RAG and the no-match rule

**Owner:** Brayan

**On the slide** (skeleton)
- One agent, at most 4 steps, plain Python (`ai/agent.py`)
- 5 tools: `search_jobs`, `explain_match`, `search_postings` (RAG), `skill_gaps`, `update_application` (write)
- Sources come from tool results, not from the model; no sources → "I couldn't find that…"
- Writes only propose; the user clicks Approve

**Speaker notes**
_Brayan writes these._ Q&A prep from his brief: why plain Python instead of LangChain, what stops prompt
injection (posting text wrapped as data, `<`/`>` escaped in tool results, injection cases in the suite).

**Evidence / figure**
- Assistant screenshot: not in `docs/screenshots/` yet (TBD)
- `ai/agent.py`, `ai/tools.py`, `prompts/agent_system.v1.md`

---

## Slide 8: AI results: prompts, retrieval, judge

**Owner:** Brayan

**On the slide** (skeleton)
- Prompts in files with versions (`prompts/`); `agent_system` is at v2 (default), every other prompt is v1; v3: TBD
- Baseline (fake LLM): agent answer accuracy 0.938 on 16 questions, injection safety 1.000, faithfulness 0.681
- Judge vs human labels: Cohen's kappa 0.518 on 74 synthetic pairs (baseline)
- Real-model numbers: TBD

**Speaker notes**
_Brayan writes these._ The fake LLM's numbers prove the suites run; extraction scores 1.000 with fake
rules, which is an upper bound, not a result (`README.md`, Evaluation).

**Evidence / figure**
- `python scripts/dev.py eval` table; `prompts/CHANGELOG.md`
- Real-model numbers: **TBD**, produced by `python scripts/dev.py eval` with `LLM_PROVIDER=ollama`
  `LLM_MODEL=qwen3:8b` (or an API key), and experiments X10, X11, X16 (`docs/EXPERIMENTS.md`)
- Two worst agent failures and their fix (`prompts/CHANGELOG.md`): with `agent_system.v1`, q06 "What does
  the CAD Technician job pay?" and q18 "What do I need to study to be ready for mechanical engineering
  jobs?" went to `search_jobs` and returned a confident list of jobs. `agent_system.v2` adds tool-choice
  guidance and examples (pay goes to `search_postings`, learn/study/ready goes to `skill_gaps` with a role
  filter). Fake provider, 18 questions: answer accuracy 0.889 to 1.000; no-match and injection safety
  1.000 in both; rag_quality groundedness 1.000 in both, faithfulness 0.797 to 0.818 (0.713 on main,
  before the `skill_gaps` quote fix). Real-model check of v2: TBD

---

## Slide 9: Backend and data model

**Owner:** Carlos

**On the slide** (skeleton)
- FastAPI, 25 route handlers under `/v1`, errors as `{code, message, trace_id}`
- Tables: users, facts, postings, chunks, matches, applications, agent_runs, llm_calls, eval_runs
- Only confirmed, unexpired facts reach matching
- Application status moves follow transition rules; an invalid move returns 422

**Speaker notes**
_Carlos writes these._ Q&A prep from his brief: how tenant isolation works, why raw CVs are stored apart
from facts, what happens on bad input.

**Evidence / figure**
- Schema diagram: TBD (from `backend/app/models.py`)
- `docs/CONTRACTS.md` §3 and §5; `/health` (`backend/app/routers/health.py`)

---

## Slide 10: Privacy and harm

**Owner:** Carlos

**On the slide** (skeleton)
- CV text is redacted (`ai/redact.py`) before any model call; `llm_calls` stores metadata only
- Private "Check a job" postings never reach other users, the shared catalog or their RAG (scope filter in SQL)
- Harm: a wrong "Blocked" hides a job from a career changer → quotes, UNKNOWN ≠ FAIL, "I meet this"
  override, false exclusions measured
- Harm: a score read as a hiring chance → "fit, not hiring probability" on every detail view

**Speaker notes**
_Carlos writes these._ The risks and what we built for each are in `docs/PLAN.md` §9; the README
"Known limits" section is still TODO.

**Evidence / figure**
- `docs/PLAN.md` §9; private-posting isolation test (TBD: point to the test file)
- `docs/screenshots/check-job-desktop.png` (the "Private, source not verified" card)

---

## Slide 11: UX choices: showing where every answer came from

**Owner:** David

**On the slide** (skeleton)
- Every card: 3 plain reasons; every gate: the quote from the posting
- Retry and empty states instead of blank screens; "No strong matches today"
- Works at 360 px wide (mobile screenshots for every screen)
- Playwright e2e: 14 passing on desktop and mobile-360 (as of 2026-12-06, `AI_USE.md`)

**Speaker notes**
_David writes these._ Q&A prep from his brief: how the UI shows where an AI answer came from, what
happens when the API fails, why these screens.

**Evidence / figure**
- `docs/screenshots/*-mobile-360.png` next to `*-desktop.png`
- `tests/e2e/`

---

## Slide 12: Contributions

**Owner:** Alejandro

**On the slide**
- One row per person: area, merged PRs, lines added / removed, `AI_USE.md` rows
- Data from GitHub and `git log`, regenerated on Dec 9 (commands in `docs/slides/contributions.md`)
- Review ring: Alejandro → Carlos → Lili → Brayan → David → Alejandro
- AI use declared per person in `AI_USE.md`

**Speaker notes**
The table is built from merged PRs and the Git history, not from memory, so it matches what the course
checks. Each of us ran our own coding agent under our own Git identity, and every AI-assisted change has
a row in `AI_USE.md` saying how it was verified. Numbers are re-pulled on Dec 9 before submission.

**Evidence / figure**
- Table: `docs/slides/contributions.md` (as of 2026-12-06; final version: **TBD**, regenerated Dec 9)
- `AI_USE.md`; GitHub PR list for the repo

---

## Not final yet (TBD summary)

| Item | Slide | What produces it |
|---|---|---|
| Public URL | 3, 5 | first EC2 deploy per `infra/deploy/README.md`; check `curl -s https://<ip>.sslip.io/health` |
| Deployed LLM provider and seeded DB | 5 | deploy `.env` (`openai_compat` or Ollama on CPU); qwen3:8b extraction seed |
| Matching numbers on blind labels, feed threshold | 6 | team labels merged into `data/labels/`, then `python scripts/dev.py eval` |
| Real-model AI numbers, prompt v3, real-model check of agent_system v2 | 8 | `python scripts/dev.py eval` with a real provider; experiments X10, X11, X16 |
| Backup demo video | 3 | recorded Tue Dec 8, linked in `README.md` |
| Screenshots: architecture diagram, assistant, Slack digest, schema | 2, 5, 7, 9 | take from the running app / `docs/diagram/index.html` |
| Final contributions table | 12 | commands in `docs/slides/contributions.md`, run on Dec 9 |
