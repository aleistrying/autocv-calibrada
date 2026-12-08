# Slide outline: final demo, Thu Dec 10

Course format: a 12-minute presentation plus 5 minutes of Q&A, at most 12-13 slides, a team contributions
slide that is checked against the Git history, and a 3-minute backup video linked in the README. D2L
submission due Wed Dec 9, 11:59 pm.

The deck is `docs/slides/deck.html` (with `anim/`, `demo/` and `NUMBERS.md` next to it; kept locally, not committed
yet): 13 slides, 11:00 of speaking time, each animated slide built step by step
from a scene in `docs/slides/anim/<name>/scene.html`. The deck holds the final on-slide text and the speaker
notes (one short cue per build step, plus an "If asked" line); this outline says what each slide is for, who
presents it, and where its evidence lives. Every number on a slide is traced in `docs/slides/NUMBERS.md`, and
`check_numbers.py` (animated-deck skill) fails the deck if one is not.

Two rules for every number. The PR or doc that measured it is cited next to it. Numbers from the fake
provider show that the code follows the prompts, not how a real model behaves; real-model numbers come from
Claude Haiku (kept) and Claude Sonnet (compared), `docs/EXPERIMENTS.md`. Labels written by an AI are marked
"AI-judged" on the slide and are never presented as a person's.

| # | Title on the slide | Deck name | Owner | Time |
|---|---|---|---|---|
| 1 | 173 → 44 worth applying to | Hook | Alejandro | 25 s |
| 2 | Job boards show everything. You filter by hand. | Problem | Alejandro | 25 s |
| 3 | The daily pipeline | How it works | Alejandro | 40 s |
| 4 | Live demo | Live demo | David, Brayan for the assistant | 5 min 15 s |
| 5 | Hard requirements are checked first | Matching | Lili | 30 s |
| 6 | Which method finds the jobs he picked? | Agreement | Lili | 30 s |
| 7 | How the assistant answers | Assistant | Brayan | 30 s |
| 8 | How the AI parts score | AI results | Brayan | 30 s |
| 9 | Under the hood | Under the hood | Carlos, Alejandro | 35 s |
| 10 | Problems we hit | What broke | Alejandro, each teammate's card | 20 s |
| 11 | What finds more jobs worth applying to? | vs LinkedIn | Alejandro | 25 s |
| 12 | The hardest problem: a fit score a person would agree with | Hardest problem | Alejandro | 30 s |
| 13 | Team contributions | Team | Alejandro | 25 s |

How the old 12-slide outline maps onto this deck: old 1 (problem) is now 1-2; old 2 (architecture) and the
removed "CV to facts" slide are now 3; old 3 (demo) is 4; old 4 (matching) is 5; old 6 (matching results) is
split between 6 and 12; old 7 and 8 (Brayan) keep their numbers; old 9 (backend) and old 5 (deployment) are 9;
old 10 (privacy and harm) is the risks step of 12; old 11 (UX) lives in the demo and in the Q&A notes below;
old 12 (contributions) is 13. Slides 10 and 11 are new.

Presenting: `python3 docs/slides/demo/serve.py`, then open `http://localhost:8765/slides/deck.html`; the
presenter view is `docs/slides/presenter.html`. `docs/slides/DEMO.md` is the demo runbook and
`python3 docs/slides/demo/check_deck.py` checks the deck end to end.

---

## Slide 1: Hook, 173 → 44 worth applying to

**Owner:** Alejandro. **Scene:** `anim/funnel`.

**On the slide**
- 173 real postings from one job search, each scored against one CV
- 26 blocked by a hard rule, 103 a weak fit, 44 worth applying to (2 Strong, 42 Possible)
- Five of the real postings with their real label

**Speaker notes**
Open with the team name: Calibrada is our five names (Carlos, Lili, Brayan, Alejandro, David), and it means
calibrated. Then let the funnel build: 173 down to 44.

**Evidence / figure**
- The Dec 6 run (Claude Haiku extraction) rescored on current `main`; the before/after counts for #70, #73
  and #75 are in the slide's "If asked" note and in `docs/slides/NUMBERS.md`, slide 1

---

## Slide 2: Job boards show everything. You filter by hand.

**Owner:** Alejandro. **Scene:** `anim/problem`.

**On the slide**
- Real postings struck through with their real reason (French required, deadline passed, master's or 7+
  years, 8+ years, 0 of 6 skills); a bar of minutes read by hand grows toward about 6 h for all 173
- AutoCV checks hard requirements first: 2 Strong, about 9 min to read, on the same time scale
- When nothing passes, the feed says "No strong matches today" instead of padding

**Speaker notes**
Job boards rank by date and keywords, so the seeker reads postings that were never a fit, while a strict
keyword filter hides jobs a career changer could get. We check hard requirements (licence, education,
location, work mode) separately from the score and show fewer jobs rather than pad the feed.

**Evidence / figure**
- Screening-time model and outside sources (Brysbaert 2019, Krueger & Mueller 2011, US BLS 2018): the
  slide's "If asked" note and `docs/slides/NUMBERS.md`, slides 1-2
- `docs/screenshots/radar-desktop.png` (the feed with reasons)

---

## Slide 3: The daily pipeline

**Owner:** Alejandro. **Scene:** `anim/daily-flow` (it also carries the old "CV to facts" slide).

**On the slide**
- 15 public job boards every morning → normalize and dedupe → the LLM reads each posting into requirements
  (`job_extract` v4) → JSON
- Your CV facts, redacted first: each confirmed fact and the CV line it came from share a number; a detail
  the CV does not state (years of R) has no number and stays null
- Match: 9 hard gates, then the fit score with its weighted breakdown (Insurance Data Analyst, 89)
- Out to the Radar feed: 3 jobs worth a look. One job is followed through every step.

**Speaker notes**
One Python process, plain modules (`ingest/`, `ml/`, `ai/`, `evals/`) behind a thin FastAPI layer and a
React app that only talks to `/v1`. Redaction (`ai/redact.py`, #80) runs before any model call, with a
preview of what the model will see; nothing unconfirmed is used. `job_extract` v4 (#90) lists fewer, truer
must-haves (7.2 → 5.9 per posting on 460 real postings); CV facts come from `cv_extract` v6 (#73).

**Evidence / figure**
- Diagram source: the Mermaid chart in `README.md` ("How it works") and `docs/diagram/index.html`
- `ingest/sources.yaml`, `prompts/job_extract.v4.md`, `ai/redact.py`, `ml/gates.py`, `ml/scorers.py`
- Ana and the demo catalog are synthetic (`data/fixtures/`); the fit and the feed are the real scorer output

---

## Slide 4: Live demo

**Owner:** David drives; Brayan narrates the assistant part.

**On the slide**
- The app embedded in the slide, with an auto demo (A), the backup video (V) and a hand-driven mode
- Journey: sign in as Ana (email, Google, or the demo user) → upload the CV, confirm facts → Radar → Check a
  job (paste a posting, or a Greenhouse, Lever, Ashby or SmartRecruiters link) → answer the UNKNOWN gate
  ("Do you hold PMP?") → Assistant → save a job, which waits for Approve → Applications

**Speaker notes**
The flow follows the e2e journey test. The assistant moment shows a tool chip with the source, then a write
that waits for Approve. Demo day runs locally on a laptop; the backup is the recorded video.

**Evidence / figure**
- `docs/slides/DEMO.md` (runbook), `docs/slides/demo/autodemo.js` (the auto demo),
  `docs/slides/demo/record.py` (the backup video)
- `docs/screenshots/journey-*`, `assistant-*`, `check-job-*`, `applications-*` (desktop and mobile-360)
- `tests/e2e/journey.spec.ts`, `radar.spec.ts`, `check-job.spec.ts`, `profile-applications.spec.ts`

**UX facts for Q&A (from the old UX slide, David)**
Every card has 3 plain reasons and every gate quotes the posting; retry and empty states instead of blank
screens. The UI audit (#22, `docs/ui-audit/2026-12-06.md`) fixed three WCAG contrast failures through the
colour tokens (the "Possible" badge 3.64 → 5.93:1, the error box trace id 3.46 → 5.66:1, the Lab chart line
2.16 → 3.09:1), and a unit test fails if an audited colour pair drops below its threshold. #58 added the
full-journey e2e and a 360 px smoke test.

---

## Slide 5: Hard requirements are checked first

**Owner:** Lili. **Scene:** `anim/gates`.

**On the slide**
- 9 gates, each quoting the posting, before any score
- Insurance Data Analyst: 9 of 9 pass, then scored (Strong, 89)
- Data Analyst, Project Delivery: PMP is not on the CV, so UNKNOWN, shown with its question
- BI Analyst in Toronto: one FAIL (location) hides it
- Pass is scored, Unknown asks, Fail is hidden

**Speaker notes**
"Or equivalent experience" softens education; a gap read only from the job title is UNKNOWN, never FAIL
(#30); degree rules are a documented matrix (`docs/EDUCATION_RULES.md`, #40). Relocation (#94): open to
moving makes the Toronto job pass, ranked lower. Deterministic and explainable; the learned ranker waits for
Phase 2 because it needs each user's own thumbs up and down.

**Evidence / figure**
- `ml/gates.py`, `ml/score.py`, `tests/unit/test_gates.py`; `docs/screenshots/radar-drawer-desktop.png`
- Synthetic demo postings with the real gate results for Ana (`docs/slides/NUMBERS.md`, slide 5)

---

## Slide 6: Which method finds the jobs he picked?

**Owner:** Lili. **Scene:** `anim/agreement`.

**On the slide**
- 158 real postings from one job search; the person's own picks are the answer key: 4 applied + 8 saved
- His tracker's formula: 6 of 12 (list size 38%); AutoCV's rules: 4 of 12 (26%, the pickiest); a Claude
  judge (AI) reading each posting: 7 of 12 (31%)
- 12 picks are too few to rank the methods

**Speaker notes**
The Claude arm is our re-rank judge prompt (`rerank_judge` v1) on Claude Haiku, with the profile redacted by
`ai/redact.py`, score ≥ 50 as the shortlist, 173 calls, about USD 0.08. Wilson 95%: 7 of 12 is 32-81%,
4 of 12 is 14-61%, so the gap is not significant.

**Evidence / figure**
- `docs/slides/NUMBERS.md`, slide 6. Only aggregate counts are in the repo: the person's postings and
  ratings are personal data and stay outside it
- Background from the old "matching results" slide: X01 baseline (64 synthetic pairs) and the model zoo
  (#44) are on slide 12; the first check against real ratings is #30 (Spearman combined_fit 0.308 → 0.367)

---

## Slide 7: How the assistant answers

**Owner:** Brayan. **Scene:** `anim/assistant`.

In the deck: "Which jobs match me in Ottawa?" → one of 5 tools, at most 4 calls → the tool result comes back
tagged as data with a numbered source → the answer cites it (no source: "I couldn't find that") → an order
injected into a posting is read, not obeyed. The wording below is Brayan's (#92).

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

## Slide 8: How the AI parts score

**Owner:** Brayan. **Scene:** `anim/ai-results`.

In the deck: a synthetic test set on top (right answer Haiku 94% / Sonnet 100%; injected orders blocked
23/23 each; grounded answers Haiku 58%, Sonnet 83%, Haiku with prompt v4 92%) and real postings below
(`job_extract` v3 → v4: 7.2 → 5.9 must-haves per posting on 460 postings; AI re-rank, top 15 worth applying,
AI-judged, on 2,638 postings: rules 10, re-rank 10, wide re-rank 12, not significant). Takeaway: Haiku with
v4, about 13× cheaper than Sonnet. The wording below is Brayan's (#92); the v4-on-Haiku run he lists as not
yet measured has since been run (#102: grounded 0.917 on two samples).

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

## Slide 9: Under the hood

**Owner:** Carlos (backend), Alejandro (deployment and automation). **Scene:** `anim/digest`.

**On the slide**
- One FastAPI process, 32 routes under `/v1`, JWT; Postgres with pgvector, or SQLite on a laptop
- A scheduler at 08:00 UTC, then one Slack digest of new matches (the message is a mock until the webhook
  exists)
- CI: 5 jobs on every PR, with fake LLM and embeddings, no key
- Demo day: a local run with a backup video; free public test on Render + Neon (sleeps after 15 idle minutes)
- One Haiku run over 173 postings: about USD 0.21

**Speaker notes**
The daily job is safe to run twice (upserts by source and id; the digest lists only postings first seen in
that run) and alerts on failed sources; it is off unless `SCHEDULER_ENABLED=true`. Errors are
`{code, message, trace_id}`; only confirmed, unexpired facts reach matching; application status moves
follow transition rules and an invalid move returns 422. The EC2 demo-day script (#64) stays ready, but
there is no AWS launch before Dec 10.

**Evidence / figure**
- Route count from `openapi.json` on the demo API; `docs/CONTRACTS.md` §3 and §5; `backend/app/models.py`
- `ingest/scheduler.py`, `ingest/alerts/slack.py`, `.github/workflows/ci.yml`, `infra/deploy/README.md`

---

## Slide 10: Problems we hit

**Owner:** Alejandro; one card per teammate, from their PRs. **Scene:** `anim/what-broke`.

**On the slide**
- Prompts cut at 4,096 tokens: Ollama's `/v1` ignored the context size; the native API with an 8k context
  fixed it (#27)
- A scoring fix made ranking worse (Spearman with the tracker 0.21 → 0.05), caught before shipping (#30)
- Hidden reasoning timed out the local model at 240 s; turning thinking off: 8 s (#59)
- Lili: gates hid good jobs (#13, #76). David: a CI break from an opentelemetry release, 1.46.1 pinned (#79).
  Brayan: a false "done" reply, guard added (#81, #102). Carlos: a duplicate-paste error 500, now a UUID (#72)

**Evidence / figure**
- The PRs above; `docs/slides/NUMBERS.md`, slide 10

---

## Slide 11: What finds more jobs worth applying to?

**Owner:** Alejandro. **Scene:** `anim/vs-linkedin`.

**On the slide** (labels are AI-judged)
- Same postings, better ranker: AutoCV's rules put 10 jobs worth applying in their top 15; an AI re-rank of
  the same postings, 15 (+5)
- Better source: LinkedIn's intern search found 9 clear yes; AutoCV's best list, 5
- 2.1% of 2,638 Canadian postings are entry level
- Where the jobs come from matters more than how they are ranked; the AI re-rank ships as an opt-in beta
  (#77, #90) and the rules still decide what is hidden

**Speaker notes**
On 2,638 postings, widening the re-rank went from 10 to 12 of 15, not significant (p = 0.63), so it ships
off by default. The LinkedIn arm is a Playwright script with fixed intern queries, not an AI agent.
Discovery (#87, #91): 84 Canadian boards found, and a headless reader took UHN from 0 to 141 postings.

**Evidence / figure**
- `docs/EXPERIMENTS.md` search3 and search4; `docs/slides/NUMBERS.md`, slide 11 (with the Wilson intervals
  and the outside sources)

---

## Slide 12: The hardest problem: a fit score a person would agree with

**Owner:** Alejandro. **Scene:** `anim/hardest`.

**On the slide**
- Six inputs (skills, experience, location, education, domain, preferences) into one fit score
- Trained models did not beat the weighted formula: nDCG@10 0.903 each, a tie
- Still hard: no person-made labels, and recall (good jobs get hidden)
- Each risk and what we built: data leaks → CV redacted, preview shown; good jobs hidden → every hide has a
  quote; a wrong reject → Unknown asks you first
- Phases: 1 Career Radar (built, the AI re-rank as a beta), 2 apply faster, 3 always on (cloud), 4 grow

**Speaker notes**
The tie is a random forest at nDCG@10 0.903 ± 0.003 (the model zoo, #44, on 64 rubric-generated pairs).
Recall on AI-written reader labels: AutoCV hides 22 of the 37 postings the reader would apply to. Privacy
and harm, from the old slide 10: private "Check a job" postings never reach other users or their RAG;
`llm_calls` stores metadata only; a score is "fit, not hiring probability" (`docs/PLAN.md` §9).

**Evidence / figure**
- `evals/reports/X01.md`, the model zoo (#44), `docs/PLAN.md` (phases and §9 risks)

---

## Slide 13: Team contributions

**Owner:** Alejandro.

**On the slide**
- One card per person: area, merged PRs as chips that link to GitHub (up to 3, then "+N more")
- AI use disclosed: `AI_USE.md`, one row per change; when it was wrong: the false "done" (i13)
- Close: "Every job checked. Only the ones worth your time." Questions? and the repo link

**Speaker notes**
The cards are built from merged PRs and the Git history, not from memory, so they match what the course
checks. Each of us ran our own coding agent under our own Git identity, and every AI-assisted change has a
row in `AI_USE.md` saying how it was verified.

**Evidence / figure**
- `docs/slides/contributions.md` (data and the commands to regenerate it before submission)

---

## Not final yet

| Item | Slide | Waiting on | What produces it |
|---|---|---|---|
| Final contributions data | 13 | Alejandro | commands in `docs/slides/contributions.md`, run on Dec 9 |
| Slack webhook (the digest is a mock until then) and the Google OAuth client | 9, 4 | Alejandro | create the webhook and set `SLACK_WEBHOOK_URL`; set `GOOGLE_CLIENT_ID` |
| Backup demo video (3 minutes, required), linked in the README | 4 | David | `docs/slides/demo/record.py` |
| Person-made labels for matching (blind labelling set) | 6, 12 | the team | labels merged into `data/labels/`, then `python scripts/dev.py eval` |
