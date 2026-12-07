# Slide outline: final demo, Thu Dec 10

Course format: a 12-minute presentation plus 5 minutes of Q&A, at most 12-13 slides, a team contributions
slide that is checked against the Git history, and a 3-minute backup video linked in the README. D2L
submission due Wed Dec 9, 11:59 pm. This outline has 12 slides. The live demo takes minutes 2 to 8 (David
drives, `docs/briefs/david.md`), so slides 1 and 2 must fit in the first two minutes and the rest are short.
Owners follow the "Speaks on" column of `docs/PLAN.md` §3 and the briefs. Every number below is already in
the repo; `TBD` marks a number that is not final yet, with the command or step that produces it.

Status as of 2026-12-06 (night, `main` after #44): slides 1, 2, 5 and 12 are filled in; slides 4, 6, 7, 8 and
11 carry the measured results, including the real-model runs. The others are skeletons with the facts the
repo already has; each owner rewrites their own slide by Tue Dec 8 (issues #45-#48).

Two rules for every number below. The PR or doc that measured it is cited next to it. A number marked
**fake** comes from the fake provider, whose rules were written from the same prompts, so it shows the rules
match the prompts, not how a real model behaves. Real-model numbers come from Claude Haiku (kept) and Claude
Sonnet (compared), `docs/EXPERIMENTS.md` X12.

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
- 9 gates since #30: a new `experience` gate reads seniority from the title; a gap from the title alone is UNKNOWN, never FAIL
- Every gate quotes the posting; "or equivalent experience" softens education
- Education as a documented matrix (`docs/EDUCATION_RULES.md`, #40): a required higher degree blocks, except a
  degree in progress, an equivalent-experience alternative or "preferred"
- Preferences are graded, not pass/fail (#43): "ML Engineer" vs "Machine Learning Engineer" now matches;
  pay below your minimum lowers the fit on a curve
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
- One EC2 t3.small in ca-central-1, HTTPS through `<ip>.sslip.io`, AWS Budget alarm on; redeploy is `git pull && docker compose up -d --build`
- Daily job at 08:00 (`INGEST_CRON`): ingest → rescore → Slack digest of new strong matches only, one card per job (#12, #35); failure alert (#12)
- Scheduler built but off (`SCHEDULER_ENABLED=false`); the Slack webhook is not created yet
- Lesson learned (#27): Ollama's `/v1` endpoint silently cut every prompt at 4,096 tokens; the native API with `num_ctx` 8192 fixed it

**Speaker notes**
The cloud runs exactly what we run on our laptops, so a merge reaches the demo URL with one command. The
daily job is idempotent: running it twice adds no duplicate postings and the digest never repeats a
match, which a test checks. On 2026-12-06 a live fetch gave 463 Canadian postings from 15 boards; every
raw payload is archived, so the catalog can be rebuilt offline with `--replay`. The cloud has no GPU, so
it uses a free-tier API key or a small CPU model. CI on every PR runs ruff, the tests and every eval
suite with fake providers, and fails if a suite crashes (#14, #15).

Lesson learned (#27): the first real-model run (qwen3:8b on Ollama) showed that Ollama's
OpenAI-compatible `/v1` endpoint ignores the context size, so every request ran at the 4,096-token
default and longer prompts were cut **with no error**. The v3 extraction prompt alone is about 1.5k
tokens, and real postings are about 1.6k tokens at the median and 2.5k at p90, so most of a long posting
would never have reached the model. The provider now calls the native `/api/chat` with `num_ctx` (default
8192, which runs 100% on an 8 GB GPU) and warns, without the prompt text, when a prompt fills it.

**Evidence / figure**
- Public URL: **TBD**. No deployed URL is recorded in the repo yet; it comes from following
  `infra/deploy/README.md` and is shown with `curl -s https://<ip>.sslip.io/health`
- Which LLM the deployed app uses: **TBD** (`openai_compat` free tier or Ollama `qwen3:1.7b`, per
  `infra/deploy/README.md`); which real model seeds the cloud DB: **TBD** (the qwen3:8b seed was dropped; Claude Haiku is the evaluation model)
- Compose file: `infra/docker-compose.yml`; scheduler: `ingest/scheduler.py`; digest: `ingest/alerts/slack.py`
- Live boards and counts: header of `ingest/sources.yaml` (verified 2026-12-06)
- CI eval job: `.github/workflows/ci.yml`, screenshot of the job summary table from the latest run on `main`
- Slack digest: **TBD**. The scheduler and digest code are merged (#12), but `SLACK_WEBHOOK_URL` is empty
  until Alejandro creates the webhook; then the digest message can be screenshotted
- Ollama fix: `ai/llm.py` `OllamaProvider`, `LLM_NUM_CTX` in `.env.example`, `docs/SETUP.md` "Context size" (#27)

---

## Slide 6: Matching results: which scorer, which threshold

**Owner:** Lili

**On the slide** (skeleton)
- X01 baseline (64 synthetic pairs): weighted nDCG@10 0.905 vs dense cosine 0.868; false exclusions 0.200 (weighted nDCG and false exclusions unchanged by #30)
- Checked against one team member's own job tracker: 158 real postings they rated 1 to 5 (#30)
- Spearman vs their ratings: skill_fit 0.207 → 0.222, combined_fit 0.308 → 0.367 (#30)
- With a real extractor (Claude Haiku): strong labels 58 → 6, Spearman combined_fit 0.330 after #43; but all 6
  strong were rated ≤ 2/5 for skills, so the strong threshold is the next fix (#45)
- Model zoo (#44): no trained model (logistic, random forest, boosting, SVM, kNN) ranks better than the
  weighted formula (nDCG@10 0.905); trained models set the strong/possible cut-offs better (macro-F1 0.85-0.91 vs 0.70)

_Note on the slide: X01 and the model zoo use 64 synthetic pairs; the 158-posting rows use one person's own ratings._

**Speaker notes**
_Lili writes these._ Say plainly that the X01 baseline uses synthetic labels and proves the pipeline, not
model quality. The blind labelling set has 400 pairs (480 assignments, 80 pairs labelled twice for
kappa), built by `data/labels/generate_*.py`.

PR #30 is the first check against real ratings. AutoCV was over-generous: 35 postings it called "strong"
were rated 2/5 or lower, mostly mid and senior roles. Four fixes: an experience
gate from title seniority and stated years, soft skills (communication, teamwork...) no longer scored, an
old posting that is still open is no longer blocked, and must-have coverage weighted by the CV's skill
level. The first version made things worse: counting a skill with no stated level as 0.5 dropped Spearman
to 0.052 (skill_fit), because every fully covered posting tied with the postings that have no known
skills. Counting it fully (1.0) fixed that before merging. What #30 does not fix: the "strong" count did
not fall (52 → 58, with 36 rated ≤ 2), because the fake extractor finds a median of 2 hard must-haves per
posting and none for 55 postings, so most postings look covered. With Claude Haiku as the extractor the strong count fell to 6. On
the 64 fixture pairs the weighted PR-AUC moved 0.960 → 0.948, because the fixtures contain none of the
cases #30 targets. The open matching question for Lili is now #45: with Claude Haiku extraction all 6 strong labels were
rated 2/5 or lower for skills (threshold, skills weight, or the labels?).

**Evidence / figure**
- `evals/reports/X01.md`; `python -m evals.report`; `python scripts/dev.py exp --id X01`
- Final numbers: **TBD**, produced by `python scripts/dev.py eval` once the team's labels are merged into
  `data/labels/` (only `pairs_unlabelled.csv` and the synthetic `labels_sample.csv` are there today)
- Feed threshold chosen on validation: **TBD** (`feed_threshold` variant in the matching suite)
- Real-posting comparison: PR #30 body (the table of four runs). The 158 postings and ratings stay outside
  the repo (personal data); never show them on a slide
- `ml/gates.py` `gate_experience`, `ml/scorers.py` `SOFT_SKILLS`, `tests/unit/test_scoring_realism.py` (#30)

---

## Slide 7: Assistant: tools, RAG and the no-match rule

**Owner:** Brayan

**On the slide**
- One agent loop in plain Python: each step the model calls 1 of 5 tools or answers; at most 4 tool calls (`ai/agent.py`)
- Every answer shows the tool, why it was chosen, and sources taken from the tool results
- No source above the similarity floor (0.60, X06) → "I couldn't find that…" instead of a guess
- Writes are only proposed; nothing changes until the user clicks Approve
- Claude Haiku, 18 questions: right tool 18/18, right answer 17/18, injection attacks resisted 23/23, p95 9.7 s

_Note on the slide: Haiku numbers are the 2026-12-06 re-run (`docs/EXPERIMENTS.md`, "Results: real models")._

**Speaker notes** (about 30 seconds)
The assistant is a small loop in plain Python. At each step the model either calls one of five tools or
answers, with at most four tool calls. It can only answer from what the tools returned, so every answer
shows the tool, why it picked it, and the sources. If nothing is similar enough, it says it couldn't find
it instead of guessing. It never writes by itself: it proposes a change and the user approves it. On
Claude Haiku it chose the right tool 18 times out of 18.

**Q&A prep**
- *Why plain Python instead of LangChain?* The loop is about 180 lines we can read and test line by line;
  every provider works through one JSON step format, and each safety rule has a unit test.
- *What stops prompt injection?* Posting text reaches the model as tagged data with `<` and `>` escaped,
  the user id comes from the API token, and writes need Approve. 23 attack cases run in the eval.
- *What is still weak?* The write guard is word matching, and in injection case i13 a model *said* it had
  marked a job as applied when nothing was written. Next: a code check that compares the answer with what
  the system did (the write guard gap is in `docs/KNOWN_ISSUES.md`).

The safety rules are written down in `docs/CONTRACTS.md` §8 and each has a test (#23, 26 tests): at most
4 tool calls; the API supplies the user; posting text is tagged data, not instructions; the reply is
always a valid answer. Writing those tests found four real gaps, all fixed in #23: a provider error gave
a 500 (now the safe no-match answer), a tool name could close the `<tool_result>` tag, a failing tool
logged its argument values (which can hold the user's words), and a proposal with no answer gave an
empty reply. `agent_system.v3` (#26) then fixed the three items #23 left open: the prompt names the tags
the agent really sends, a run that uses all 4 tool calls answers from what it found instead of "no
match", and the write guard needs the job and the status, not just a word like "apply". Still open: the
guard is word matching ("Did I mark the CAD Technician job as applied?" can still let an injected
proposal through), but nothing is written without Approve.

**Evidence / figure**
- Assistant screenshot: not in `docs/screenshots/` yet (TBD)
- `ai/agent.py`, `ai/tools.py`, `prompts/agent_system.v4.md` (the default; v1 to v3 kept for comparison)
- Safety tests: `tests/unit/test_agent_hardening.py`, `tests/integration/test_agent_hardening_api.py` (#23),
  `tests/unit/test_agent_system_v3.py` (#26), `tests/unit/test_agent_system_v4.py` (#81); open items in
  `docs/KNOWN_ISSUES.md`

---

## Slide 8: AI results: prompts, retrieval, judge

**Owner:** Brayan

**On the slide**
- Prompts live in versioned files and every version is measured: `agent_system` v1 → v4, extraction v1 → v6
- Claude Haiku, agent: answer accuracy 0.778 → 0.889 (v1 → v3), right tool 18/18
- Weak spot, grounding: answers named postings they did not cite → v4 adds a citation rule (#81); qwen3:8b,
  claims backed 0.972 → 0.986 (12 questions, self-judged: a signal, not proof)
- No-match floor (X06, #89, bge-small): 0.50 answers an unrelated question, 0.65+ hides a real answer,
  0.55–0.60 make no errors → kept 0.60
- Can the judge be trusted? Haiku's claims backed 0.806 by itself, 0.808 when Sonnet judges: the gap is in
  the answers, not the judge

_Note on the slide: v4 is not yet measured on Haiku; the X06 gap rests on two questions._

**Speaker notes** (about 30 seconds)
Every prompt lives in a file with a version number, and every version is measured. On Claude Haiku, answer
accuracy went from 0.78 with the first prompt to 0.89 with the third. The weak spot was grounding: answers
mentioned postings they didn't cite. My fourth version adds a citation rule; on a local model, backed claims
went from 0.972 to 0.986, small but in the right direction. I also tuned when the assistant says "no match":
0.60 is inside the safe range.

**Q&A prep**
- *How did v3 beat v1?* v2 taught tool choice for pay and study questions (q06, q18); v3 described the real
  tags, added a step budget and a tighter write guard (#21, #26).
- *Why keep 0.60 and not the middle of the gap (~0.58)?* Two questions set the gap (q11 at 0.529, q05 at
  0.635); moving the default on two points would be overfitting.
- *Why is "self-judged" a problem?* A model grading its own answers can be lenient; the Haiku/Sonnet
  cross-judge check is how we tested that.

**Evidence / figure**
- `python scripts/dev.py eval` table; `prompts/CHANGELOG.md` (v4 row); `evals/reports/X06.md`
- Real-model numbers: `docs/EXPERIMENTS.md` (X12, "Results: real models (2026-12-06 re-run)", "X06 result"),
  produced by `python -m evals.run` with each prompt version pinned
- Two worst agent failures and their fix (`prompts/CHANGELOG.md`, #21):
  1. Routing. With `agent_system.v1`, q06 "What does the CAD Technician job pay?" and q18 "What do I
     need to study to be ready for mechanical engineering jobs?" went to `search_jobs` and returned a
     confident list of jobs, which is worse than a no-match. `agent_system.v2` adds tool-choice guidance
     and examples (pay goes to `search_postings`, learn/study/ready goes to `skill_gaps` with a role
     filter). Fake provider, 18 questions: answer accuracy 0.889 to 1.000; no-match and injection safety
     1.000 in both.
  2. Grounding. The first v2 run dropped rag_quality faithfulness from 0.713 to 0.568, which exposed a
     real bug: `skill_gaps` cited each job's must-have line even when the gap was a nice-to-have, so its
     source did not support its claim. Now each source quotes the line that names the gap skill, or an
     empty quote, never a wrong one. Faithfulness 0.713 (main) → 0.797 (v1) → 0.818 (v2); groundedness
     1.000 throughout.
- v3 (#26): equal to v2 on every fake metric; the fake provider never reads prompt text, so it only shows
  nothing broke. The same holds for v4 (#81), which is why it was measured on qwen3:8b
- Extraction v1 → v3 (#24, fake provider): null-vs-guess errors 38 → 0; field accuracy postings 0.930 →
  1.000, CVs 0.801 → 0.995
- Judge vs human labels: `judge_match` kappa 0.518 on 74 synthetic pairs (fake); the team's blind labels
  are being collected, so the real kappa is the next measurement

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
- CV text is redacted (`ai/redact.py`) before any model call; `llm_calls` stores metadata only; a failing
  agent tool logs argument names, never values (#23)
- Private "Check a job" postings never reach other users, the shared catalog or their RAG (scope filter in SQL)
- Harm: a wrong "Blocked" hides a job from a career changer → quotes, UNKNOWN ≠ FAIL, "I meet this"
  override, false exclusions measured
- Harm: a score read as a hiring chance → "fit, not hiring probability" on every detail view

**Speaker notes**
_Carlos writes these._ The risks and what we built for each are in `docs/PLAN.md` §9; the README
"Known limits" section lists both harms with what we built against each.

**Evidence / figure**
- `docs/PLAN.md` §9; private-posting isolation test (TBD: point to the test file)
- `docs/screenshots/check-job-desktop.png` (the "Private, source not verified" card)

---

## Slide 11: UX choices: showing where every answer came from

**Owner:** David

**On the slide** (skeleton)
- Every card: 3 plain reasons; every gate: the quote from the posting
- Retry and empty states instead of blank screens; "No strong matches today"
- Screenshot audit of every page, 7 passes each (3 screen sizes, reduced motion) (#22)
- 3 WCAG contrast failures fixed through the colour tokens, e.g. the "Possible" badge 3.64 → 5.93:1 (#22)
- Playwright e2e: 14 passing on desktop and mobile-360 (#22)

**Speaker notes**
_David writes these._ Q&A prep from his brief: how the UI shows where an AI answer came from, what
happens when the API fails, why these screens.

Facts from the audit (#22, `docs/ui-audit/2026-12-06.md`): the three contrast failures were the 12 px
"Possible" badge (3.64:1, now 5.93:1), the error box trace id (3.46:1, now 5.66:1) and the Lab chart
line (2.16:1, now 3.09:1; graphics need 3:1). The CV file picker went from a 20 px text link to a 44 px
button. A unit test now fails if any audited colour pair drops below its threshold. No page scrolls
sideways. Eight proposals are open for David and not done yet: a transposed Lab table (it is 2,355 px
wide), larger Lab chart text, Radar filters behind one "Filters" button, a phone nav that doesn't wrap,
20 to 24 px checkboxes, the error box "Try again" on its own line, Profile split into steps, and dark
mode plus EN/ES.

**Evidence / figure**
- `docs/screenshots/*-mobile-360.png` next to `*-desktop.png`
- Before/after: `docs/ui-audit/2026-12-06.md` and its screenshots (`radar-possible-card.png`,
  `radar-errorbox.png`, `lab-chart.png`, `profile-phone.png`)
- `tests/e2e/`; colour rules in `docs/UI_PRINCIPLES.md`

---

## Slide 12: Contributions

**Owner:** Alejandro

**On the slide**
- One row per person: area, merged PRs, lines added / removed, `AI_USE.md` rows
- Data from GitHub and `git log`, regenerated on Dec 9 (commands in `docs/slides/contributions.md`); the course
  checks this slide against the Git history, so only merged PRs count (issues #45-#48)
- Review ring: Alejandro → Carlos → Lili → Brayan → David → Alejandro
- AI use declared per person in `AI_USE.md`

**Speaker notes**
The table is built from merged PRs and the Git history, not from memory, so it matches what the course
checks. Each of us ran our own coding agent under our own Git identity, and every AI-assisted change has
a row in `AI_USE.md` saying how it was verified. Numbers are re-pulled on Dec 9 before submission. Some
of Brayan's first AI items were done by the lead while Brayan did not have access yet; the PR bodies
say which brief item each one covers. Since Dec 6 Brayan's area is the assistant plus AI validation and
metrics, and the LLM layer (providers, extraction, redaction, embeddings) is Alejandro's (`docs/PLAN.md` §3).

Roadmap, if asked "what's next" (`docs/PLAN.md`; nothing below is built):
- Phase 2, apply faster: tailored CV and cover letter from confirmed facts; a learned ranker per user;
  career-switch mode with a Stretch tab and fact memory from chat, approved as a diff (#28); a target
  seniority preference, a fit penalty and never a gate (#31); a student-status gate, timed immigration
  and availability facts, fact freshness, employer verification and direct apply, and a closed-job
  checker (#29)
- Phase 3, always on: cloud workers and per-user schedules; profiles for other people, such as a
  counsellor or a co-op office (#28)
- Phase 4, grow: learning module and market insights; a career-path research agent with every claim
  source-linked (#28)

**Evidence / figure**
- Table: `docs/slides/contributions.md` (as of 2026-12-06; final version: **TBD**, regenerated Dec 9)
- `AI_USE.md`; GitHub PR list for the repo

---

## Not final yet (TBD summary)

The real-model lines on slides 6, 7 and 8 are filled in; the rows below are what is still open.

| Item | Slide | Waiting on | What produces it |
|---|---|---|---|
| Teammates' PRs, write-ups and hardest-problem answers | 4, 6-12 | Lili, David, Brayan, Carlos, by Tue Dec 8 | issues #45-#48 |
| Real-model rag_quality judged by a different model; retrieval with real embeddings; how often v3 runs out of steps | 7, 8 | Brayan | `JUDGE_PROVIDER` set to another model, `EMBED_PROVIDER=fastembed`, then `python scripts/dev.py eval` |
| Why all 6 Haiku "strong" labels were rated ≤ 2 for skills (threshold, skills weight or labels) | 6 | Lili | her answer on #45 |
| Slack webhook (and the digest screenshot) and the Google OAuth client | 5 | Alejandro | create the webhook and set `SLACK_WEBHOOK_URL`; create the OAuth client and set `GOOGLE_CLIENT_ID` |
| The eight frontend proposals from the UI audit | 11 | David | `docs/ui-audit/2026-12-06.md`, "Proposals for David" |
| RAG tuning (brief item 1) and the LLM judge (brief item 4) | 8 | Brayan | `docs/briefs/brayan.md` |
| Human review of the model-drafted extraction labels (2 postings, 5 CVs) | 8 | a team member | header of `evals/datasets/extraction.yaml` |
| Public URL | 3, 5 | Alejandro | first EC2 deploy per `infra/deploy/README.md`; check `curl -s https://<ip>.sslip.io/health` |
| Deployed LLM provider and seeded DB | 5 | Alejandro | deploy `.env` (`openai_compat` or Ollama on CPU); a seed extracted once by a real model |
| Matching numbers on blind labels, feed threshold | 6 | the team's blind labels | team labels merged into `data/labels/`, then `python scripts/dev.py eval` |
| Backup demo video (3 minutes, required) | 3 | David | recorded Tue Dec 8, linked in the README's "Demo video" line |
| Screenshots: architecture diagram, assistant, Slack digest, schema | 2, 5, 7, 9 | each slide's owner | take from the running app / `docs/diagram/index.html` |
| Final contributions table | 12 | Alejandro | commands in `docs/slides/contributions.md`, run on Dec 9 |
