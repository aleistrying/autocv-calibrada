# Slide outline: final demo, Thu Dec 10

Course format: a 12-minute presentation plus 5 minutes of Q&A, at most 12-13 slides, a team contributions
slide that is checked against the Git history, and a backup video linked in the README (ours: 2 min 21 s,
recorded Dec 8 from the auto demo). D2L submission due Wed Dec 9, 11:59 pm.

The deck (`docs/slides/deck.html`), its numbers file (`NUMBERS.md`), the demo runbook (`DEMO.md`), the speaking
scripts (`SCRIPTS.md`), the presenter view, `anim/`, `demo/`, the videos, the PowerPoint (`AutoCV_final_deck.pptx`) and the PDF
(`AutoCV_final_deck.pdf`) are all in `docs/slides/`. The deck has 12 slides, 11:03 of speaking time inside the 12-minute slot, each animated
slide built step by step from a scene in `docs/slides/anim/<name>/scene.html`. The deck holds the final on-slide text and the speaker
notes (one short cue per build step, plus an "If asked" line); this outline says what each slide is for, who
presents it, and where its evidence lives. Every number on a slide is traced in [`NUMBERS.md`](NUMBERS.md), and
`check_numbers.py` (animated-deck skill) fails the deck if one is not.

**Dec 9 changes (12 slides).** "Tools we used" is merged into "Under the hood" (the tool names are on its cards, the lessons are in
its notes). "Who finds the jobs?" is cut; its numbers moved to the notes of the hardest-problem slide. A new "Safeguards" slide
(Lili) shows limits, approvals and what the system does when it does not know; the "Risks" step of the hardest-problem slide moved into it.
The Team slide now shows two or three merged PR links per person. The numbered sections further down keep the old 13-slide numbers; the table below is current.

Two rules for every number. The PR or doc that measured it is cited next to it. Numbers from the fake
provider show that the code follows the prompts, not how a real model behaves; real-model numbers come from
Claude Haiku (kept) and Claude Sonnet (compared), `docs/EXPERIMENTS.md`. Labels written by an AI are marked
"AI-judged" on the slide and are never presented as a person's.

What the audience sees carries no meta text: no owner names, PR numbers or process notes on screen. The slide
footer shows only the page number; the owner of each slide appears in the presenter view
([`docs/slides/presenter.html`](presenter.html)) and in this outline. PR numbers, sources and caveats live in the speaker notes
and in [`docs/slides/NUMBERS.md`](NUMBERS.md). A data-honesty label stays on screen only where a number would otherwise
mislead (for example "synthetic test set" on slide 8).

| # | Title on the slide | Deck name (`data-title`) | Owner (presenter view only) | Time |
|---|---|---|---|---|
| 1 | Out of 173 jobs, which 44 are worth your time? | Worth your time? | Alejandro | 25 s |
| 2 | Job boards show everything. You filter by hand. | Boards show it all | Alejandro | 25 s |
| 3 | The daily pipeline | The daily pipeline | Alejandro | 40 s |
| 4 | Live demo | Live demo | David, Brayan for the assistant | 5 min 15 s |
| 5 | Hard requirements are checked first | Hard requirements first | Lili | 30 s |
| 6 | How the assistant answers | Assistant answers | Brayan | 30 s |
| 7 | How the AI parts score | How the AI parts score | Brayan | 33 s |
| 8 | Safeguards: limits, approvals, "I don't know" (flow: CV, Redact, Model, Unsure?, Approve, Saved; 6 presses, caption "The assistant proposes. Only you approve.") | Safeguards | Lili | 40 s |
| 9 | Under the hood (with the tools we used) | Under the hood | Carlos | 45 s |
| 10 | Problems we hit | Problems we hit | Carlos, one row per teammate | 25 s |
| 11 | The hardest problem: a fit score a person would agree with, then "What's next: the phases" | Hardest problem, phases | Lili | 30 s |
| 12 | Team contributions | Team contributions | Alejandro | 25 s |
| | **Total** | | | **11 min 03 s** |

**Speakers (Dec 9):** Alejandro 1-3, 12; David 4 (Brayan for the assistant part); Brayan 6, 7; Lili 5, 8, 11; Carlos 9, 10. Each speaker's last note ends with "Over to …".

**Cut on Dec 7: "What finds more jobs worth applying to?" (vs LinkedIn).** Its purpose was unclear on two
watch-throughs, so the slide and its scene were removed. Its one takeaway, "where the jobs come from matters more
than how they are ranked" (an AI re-rank of the same postings gave +5 worth applying in the top 15, AI-judged;
LinkedIn's intern search found 9 clear yes against our best list's 5; 2.1% of the 2,638 Canadian postings in the
search4 run, where 98 of 99 boards answered, are entry level), is now in the speaker notes of slide 12 (the
hardest problem), with the old slide's detail.

How the first 12-slide outline maps onto this deck: old 1 (problem) is now 1-2; old 2 (architecture) and the
removed "CV to facts" slide are now 3; old 3 (demo) is 4; old 4 (matching) is 5; old 6 (matching results) is
split between 6 and 12; old 7 and 8 (Brayan) keep their numbers; old 9 (backend) and old 5 (deployment) are 9;
old 10 (privacy and harm) is the risks step of 12; old 11 (UX) lives in the demo and in the Q&A notes below;
old 12 (contributions) is 13. Slides 10 (tools) and 11 (what broke) are new.

Presenting: `python3 docs/slides/demo/serve.py`, then open `http://localhost:8765/slides/deck.html` (or play the PowerPoint, see DEMO.md); the
presenter view is [`docs/slides/presenter.html`](presenter.html). [`docs/slides/DEMO.md`](DEMO.md) is the demo runbook and
`python3 docs/slides/demo/check_deck.py` checks the deck end to end.

---

## Slide 1: Hook, "Out of 173 jobs, which 44 are worth your time?"

**Owner:** Alejandro. **Scene:** `anim/funnel`.

**On the slide**
- The question "Out of 173 jobs, which 44 are worth your time?", then the funnel builds
- 173 real postings from one job search, each scored against one CV
- 26 blocked by a hard rule, 103 a weak fit, 44 worth applying to (2 Strong, 42 Possible)
- Five of the real postings with their real label

**Speaker notes**
Open with the team name: Calibrada is our five names (Carlos, Lili, Brayan, Alejandro, David), and it means
calibrated. Then let the funnel build: 173 down to 44.

**Evidence / figure**
- The Dec 6 run (Claude Haiku extraction) rescored on current `main`; the before/after counts for #70, #73
  and #75 are in the slide's "If asked" note and in [`docs/slides/NUMBERS.md`](NUMBERS.md), slide 1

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
  slide's "If asked" note and [`docs/slides/NUMBERS.md`](NUMBERS.md), slides 1-2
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
- The app embedded in the slide, with an auto demo (A), the backup video (V, 2 min 21 s, re-recorded Dec 8 afternoon) and a
  hand-driven mode
- Four steps to watch, with no presenter names under them (who presents each part is in the presenter view)
- Journey: sign in as Ana (email, Google, or the demo user) → upload the CV, confirm facts → Radar → Check a
  job (paste a posting, or a Greenhouse, Lever, Ashby or SmartRecruiters link) → answer the UNKNOWN gate
  ("Do you hold PMP?") → Assistant → save a job, which waits for Approve → Applications

**Speaker notes**
The flow follows the e2e journey test. The assistant moment shows a tool chip with the source, then a write
that waits for Approve. Demo day runs locally on a laptop; the backup is the recorded video.

**Evidence / figure**
- [`docs/slides/DEMO.md`](DEMO.md) (runbook), `docs/slides/demo/autodemo.js` (the auto demo),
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
- Synthetic demo postings with the real gate results for Ana ([`docs/slides/NUMBERS.md`](NUMBERS.md), slide 5)

---

## Slide 6: Who finds the jobs a real job seeker picked?

**Owner:** Lili. **Scene:** `anim/agreement`.

**On the slide**
- 158 real postings from one job search; the job seeker's own picks are the answer key: 4 applied + 8 saved
- Their tracker's formula: 6 of 12 (list size 38%); our rules: 4 of 12 (26%, the pickiest); a Claude judge
  (tagged AI) reading each posting: 7 of 12 (31%)
- One sentence of takeaway: "The AI judge found the most, 7 of 12; our rules were the pickiest, 4 of 12."

**Speaker notes**
The Claude arm is our re-rank judge prompt (`rerank_judge` v1) on Claude Haiku, with the profile redacted by
`ai/redact.py`, score ≥ 50 as the shortlist, 173 calls, about USD 0.08. Wilson 95%: 7 of 12 is 32-81%,
4 of 12 is 14-61%, so the gap is not significant: 12 picks are too few to call a winner (said in the
notes, not on screen).

**Evidence / figure**
- [`docs/slides/NUMBERS.md`](NUMBERS.md), slide 6. Only aggregate counts are in the repo: the person's postings and
  ratings are personal data and stay outside it
- Background from the old "matching results" slide: X01 baseline (64 synthetic pairs) and the model zoo
  (#44) are on slide 12; the first check against the job tracker's own formula scores (not a person's ratings)
  is #30 (Spearman combined_fit 0.308 → 0.367)

---

## Slide 7: How the assistant answers

**Owner:** Brayan. **Scene:** `anim/assistant`.

**On the slide** (the deck as it is now, one build step each): "Which jobs match me in Ottawa?" → it picks one of
5 tools, at most 4 calls → the tool result comes back tagged as data with a numbered source → the answer cites it
(no source: "I couldn't find that") → an order injected into a posting is read, not obeyed.

**Brayan's write-up (#92), kept for the Q&A** (the deck shows the shorter version above; its numbers are in the
speaker notes)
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
Claude Haiku, the team measured that it chose the right tool 18 times out of 18.

**Q&A prep**
- *Why plain Python instead of LangChain?* The loop is about 180 lines we can read and test line by line;
  every provider works through one JSON step format, and each safety rule has a unit test.
- *What stops prompt injection?* Posting text reaches the model as tagged data with `<` and `>` escaped,
  the user id comes from the API token, and writes need Approve. 23 attack cases run in the eval.
- *What is still weak?* The write guard is word matching, and in injection case i13 a model *said* it had
  marked a job as applied when nothing was written. #102 added a code guard (`ai.agent.guard_claims`) that
  rewrites any sentence claiming a proposed change is made; a full check of the answer against what the system
  did is still future work (the write guard gap is in `docs/KNOWN_ISSUES.md`).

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
- Assistant screenshots: `docs/screenshots/assistant-desktop.png` (an answer with its sources) and
  `docs/screenshots/assistant-approve-desktop.png` (a proposed change waiting for Approve)
- `ai/agent.py`, `ai/tools.py`, `prompts/agent_system.v4.md` (the default; v1 to v3 kept for comparison)
- Safety tests: `tests/unit/test_agent_hardening.py`, `tests/integration/test_agent_hardening_api.py` (#23),
  `tests/unit/test_agent_system_v3.py` (#26), `tests/unit/test_agent_system_v4.py` (#81); open items in
  `docs/KNOWN_ISSUES.md`

---

## Slide 8: How the AI parts score

**Owner:** Brayan. **Scene:** `anim/ai-results`.

In the deck (redesigned Dec 9: icon visuals per step, no tiles; 5 steps): the same numbers for Claude Haiku under a
"synthetic test set" label, then a strip (right tool 18/18, a dial at Strong 0.70 with P 0.875 / R 0.636, 1 of 18 wrong,
"Shown each time") and a badge pair, Tested on Claude Haiku -> Live app: Amazon Nova on Bedrock. Numbers: right answer 94% (17 of 18, the Dec 6 re-run), injected orders blocked
23/23, and "cites its sources" 83% with prompt v3 → 92% with v4 on the same day, same code and Sonnet judge (#102,
two v4 samples; one answer in 12, so the claim is "meets the targets", not "better"). The earlier "58% → 92%"
compared a Dec 6 v3 run with the Dec 7 v4 runs and was removed. Takeaway: "Tested on Claude Haiku, 13× cheaper than
Sonnet; demo: Nova" (the live demo runs Amazon Nova on Bedrock). Sonnet's scores (100% right, 23/23, 83% grounded), extraction on real
postings (`job_extract` v3 → v4: 7.2 → 5.9 must-haves per posting on 460 postings) and the AI re-rank on the
search4 run's 2,638 postings (10 → 12 of 15 when widened, AI-judged, not significant) moved to the speaker notes. The wording below
is Brayan's (#92); the v4-on-Haiku run he lists as not yet measured has since been run.

**Brayan's write-up (#92), kept for the Q&A** (not what the deck shows; the deck's three tiles are described above)
- Prompts live in versioned files and every version is measured: `agent_system` v1 → v4, extraction v1 → v6
- Claude Haiku, agent: answer accuracy 0.778 → 0.889 (v1 → v3, first X12 run, before the #57 eval fixes); the
  Dec 6 re-run of v3: right answer 17/18 (0.944), right tool 18/18
- Weak spot, grounding: answers named postings they did not cite → v4 adds a citation rule (#81); qwen3:8b,
  claims backed 0.972 → 0.986 (12 questions, self-judged: a signal, not proof)
- No-match floor (X06, #89, bge-small): 0.50 answers an unrelated question, 0.65+ hides a real answer,
  0.55–0.60 make no errors → kept 0.60
- Can the judge be trusted? Haiku's claims backed 0.806 by itself, 0.808 when Sonnet judges: the gap is in
  the answers, not the judge

_Note on the slide: v4 was measured on Haiku on Dec 7 (Sonnet judge, two samples): grounded 11/12 in both,
against 10/12 for v3 the same day (`docs/EXPERIMENTS.md`, "Assistant: approve guard"); the X06 gap rests on two
questions._

**Speaker notes** (about 30 seconds)
Every prompt lives in a file with a version number, and every version is measured. On Claude Haiku, in the
first run, answer accuracy went from 0.78 with the first prompt to 0.89 with the third; the re-run of the third
got 17 of 18. The weak spot was grounding: answers mentioned postings they didn't cite. My fourth version adds a
citation rule; on Haiku it was grounded on 11 of 12 answers in two samples, against 10 of 12 for v3 the same day,
which meets our targets but is one answer, within noise. I also tuned when the assistant says "no match":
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
- Judge vs human labels: `judge_match` kappa 0.518 on 74 synthetic pairs (fake). The team's labels now exist
  (#145: 400 pairs, kappa 0.654 between teammates on the 80 labelled twice), but the judge has not been re-run
  against them

---

## Slide 9: Under the hood

**Owner:** Carlos (backend, deployment and automation; Alejandro built the automation and answers its questions). **Scene:** `anim/digest`.

**On the slide**
- One FastAPI process, 37 routes under `/v1`, JWT; Postgres with pgvector, or SQLite on a laptop
- A scheduler at 08:00 UTC, then one Slack digest of new matches (posted through the team's Incoming Webhook,
  which is live: a real scheduled run on Dec 8 posted 3 digests, HTTP 200; the slide shows an example message)
- CI: GitHub Actions on every PR and push to main (paused Dec 7 when the free minutes ran out, running again; the
  card lists 5 check groups); the same gate
  (`python scripts/dev.py test`) also runs locally before every merge (the fake LLM and embeddings, no key needed,
  are said in the notes)
- Demo day: live on EC2 (ca-central-1) with Bedrock; backups: local run, video; free public test on Render + Neon (sleeps after 15 idle minutes)
- One Haiku run over 173 postings: about USD 0.21

**Speaker notes**
The daily job is safe to run twice (upserts by source and id; the digest lists only postings first seen in
that run) and alerts on failed sources; it is off unless `SCHEDULER_ENABLED=true`. Errors are
`{code, message, trace_id}`; only confirmed, unexpired facts reach matching; application status moves
follow transition rules and an invalid move returns 422. On Dec 10 the app runs live on an EC2 instance (ca-central-1) with Bedrock models (Nova for
extraction and the agent, Titan V2 embeddings, Nova Lite for the redaction second pass), opened on the laptop by its
public IP and torn down (`demo_day.sh down`/`destroy`) shortly after the demo. The local fake-model run and the
recorded video are the backups.

**Evidence / figure**
- Route count from `openapi.json` on the demo API; `docs/CONTRACTS.md` §3 and §5; `backend/app/models.py`
- `ingest/scheduler.py`, `ingest/alerts/slack.py`, `.github/workflows/ci.yml`, `infra/deploy/README.md`

---

## Slide 10: Tools we used, and what we learned

**Owner:** Alejandro. Plain slide (no scene), one row per build step.

**On the slide** (five rows from the table in `docs/FINAL_REPORT.md` §7.7; tool → what we learned)
- GitHub Actions CI → paused on Dec 7 when the free minutes ran out, running again on every PR and push; the same gate runs locally in one command
- Docker containers → one image on a laptop, EC2 and Render; Render's free tier sleeps, so the demo runs locally
- PostgreSQL + pgvector, SQLite on laptops → foreign keys fit postings and matches; the two engines differ
- Claude Haiku via a provider-agnostic layer → about 13× cheaper than Sonnet; tests need no key
- Slack webhook for alerts, WhatsApp for chat → a missing webhook never blocks development

**Speaker notes**
The alternatives we weighed (Teams, Trello/JIRA/ZenHub, SVN/Bitbucket, Travis/Jenkins, VMs and VirtualBox,
MongoDB, Azure Cognitive Services/AutoML) and why we chose each tool are in the report table. EC2 runs on the
Nitro hypervisor (Type-1); a laptop VM in VirtualBox would be Type-2, which Docker made unnecessary.

**Evidence / figure**
- `docs/FINAL_REPORT.md` §7.7, `docs/KNOWN_ISSUES.md` ("CI paused", "SQLite vs PostgreSQL"),
  `infra/deploy/FREE_PUBLIC_TEST.md`, `docs/EXPERIMENTS.md` ("Results: real models (2026-12-06 re-run)", "Cost")

---

## Slide 11: Problems we hit

**Owner:** Carlos reads one row per teammate, by name. **Scene:** `anim/what-broke`.

**On the slide** (one row per person, problem → fix in plain words; no PR numbers or metrics on screen)
- Alejandro: long postings were cut off, with no error → the model now reads the whole posting
- Lili: tied scores were ranked at random → ties now share an average rank (#76; hybrid RRF nDCG@10 0.8716 → 0.8954). Her choice in #62
- David: a library update broke the build → pinned the version that works
- Brayan: the assistant said "done" when nothing was saved → it never claims a change it didn't make
- Carlos: pasting a job twice gave an error → every paste gets its own ID

**Speaker notes**
One short cue per row. The detail is in the notes: Ollama's `/v1` ignored the context size, so prompts were
cut at 4,096 tokens; the native API with an 8k context fixed it (#27). Also Alejandro's: a scoring fix that
made ranking worse, caught before shipping (#30), and hidden reasoning that timed out the local model, fixed
by turning thinking off (#59). Lili #13 and #76; David #6, pinned in #79; Brayan #81, guard in #102; Carlos #72.

**Evidence / figure**
- The PRs above; [`docs/slides/NUMBERS.md`](NUMBERS.md), "What broke"

---

## Slide 12: The hardest problem: a fit score a person would agree with

**Owner:** Lili (the fit score and its labels are her area). **Scene:** `anim/hardest`.

**On the slide**
- Six inputs (skills, experience, location, education, domain, preferences) into one fit score
- Trained models did not beat the weighted formula: nDCG@10 0.903 each, a tie
- Still hard: few person-made labels (the team's 400 pairs, #145; thresholds tuned on them did not beat the
  shipped ones on TEST); recall (good jobs get hidden); and our rules found the fewest of a real job seeker's
  picks (4 of 12, slide 6)
- Each risk and what we built: data leaks → CV redacted, preview shown; good jobs hidden → every hide has a
  quote; a wrong reject → Unknown asks you first
- Second title "What's next: the phases": 1 Career Radar (built, the AI re-rank as a beta), 2 apply faster,
  3 always on (cloud), 4 grow

**Speaker notes**
The tie is a random forest at nDCG@10 0.903 ± 0.003 (the model zoo, #44, on 64 rubric-generated pairs); the
weighted formula is 0.903 since #75's direction fit and was 0.905 in the zoo run before it.
Recall on AI-written reader labels: AutoCV hides 22 of the 37 postings the reader would apply to. Privacy
and harm, from the old slide 10: private "Check a job" postings never reach other users or their RAG;
`llm_calls` stores metadata only; a score is "fit, not hiring probability" (`docs/PLAN.md` §9). If asked
"what finds more jobs?": the takeaway of the cut vs LinkedIn slide (source matters more than ranking; see the
note under the slide table above), from `docs/EXPERIMENTS.md` search3 and search4. Discovery (#87, #91): 84
Canadian boards found, and a headless reader took UHN from 0 to 141 postings.

**Evidence / figure**
- `evals/reports/X01.md`, the model zoo (#44), `docs/PLAN.md` (phases and §9 risks)

---

## Slide 13: Team contributions

**Owner:** Alejandro.

**On the slide**
- One card per person: name, role and 2-3 plain-language things they built; no PR numbers and no "+N more"
- Close: "Every job checked. Only the ones worth your time." Questions? and the repo link

The PR detail behind each card and the AI-use line (`AI_USE.md`, one row per change; when it was wrong: the
false "done", i13) are in the speaker notes.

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
