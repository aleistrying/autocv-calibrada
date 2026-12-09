# AutoCV Calibrada — project plan

Team **Latin Mafia**: **Ca**rlos · **Li**li · **Br**ayan · **A**lejandro · **Da**vid → *Calibrada*
(Spanish for "calibrated"). The pitch: a job feed whose cut-off is calibrated on labelled data
instead of padded with jobs that don't fit. *"Jobs that actually fit."*

This plan is phased. **Phase 1 is the course deliverable** (presentation Thu Dec 10, D2L submission due
Wed Dec 9 at 11:59 pm). Later phases build the full product we actually want to use ourselves, at least
locally. Every phase keeps the previous one working. The core (finding jobs that genuinely fit) gets the most
care in every phase.

Status words used below: **Done (#PR)** = merged into `main`; **Open** = still Phase 1 work, with its owner;
**Deferred** = moved to a later phase, with the reason. Status as of 2026-12-08 (`main` after #144).

---

## 1. Phases

### Phase 1 — Career Radar (course deliverable)
| Feature | What the user sees | Done when | Status |
|---|---|---|---|
| Sign-in | Google sign-in for each of us; "Continue as Ana/Ben (demo)" for testing and agents | two users can't see each other's data (tests) | Done in the Day-0 skeleton (demo login, Google ID-token check, isolation tests in `tests/integration/`); email sign-in and "New user (demo)" #82. The Google OAuth Web client exists; the button shows wherever `GOOGLE_CLIENT_ID` is set (the deck's demo server runs without it) |
| Profile | upload CV → extracted facts with the quote they came from → confirm / edit / remove; preferences with "hard" vs "nice to have" | only confirmed, unexpired facts are used for matching | Done: UI #9; `cv_extract` v1 → v6 (#24, #34, #57, #73); redaction before the model and a privacy preview #80; facts grouped and sorted by importance with dates, and a prefilled preferences onboarding #67 |
| **Radar (core)** | a short, ranked feed of jobs that pass the hard gates; 3 plain reasons per card; "Needs your answer" for unknowns; filters (posted window, city, work mode, education, sort); "No strong matches today" instead of padding | cross-profession test suite passes; evaluation numbers in the Lab | Done: UI #7; taxonomy and gates #13; scoring realism #30, #34; education matrix #40; graded preferences #43. Matching on the team's 400 labelled pairs (#145, `ml/reports/matching_report.md`): the DEV-calibrated thresholds did not beat the shipped ones on TEST, so they stay. X25 (#152): a model trained on these labels, with or without rule-made examples, does not beat the formula on TEST. **Open (Lili):** whether an unresolved mandatory licence should cap Strong (the 2 false Strong cases) |
| **Check a job (core)** | paste any job description → same gates, score and reasons, marked "Private, source not verified" | private jobs never reach other users, the shared catalog or RAG for others | Done: skeleton + UI #8; a link, a file or any text, no title or company to type #65 |
| Assistant | ask about your jobs; shows the tool it used, why, and the sources; says "I couldn't find that…" when it can't; write actions need Approve | 18-question suite reported per prompt version | Done: 18 questions #19, `agent_system` v2/v3 #21, #26, safety #23; real-model run (Claude Haiku and Sonnet, `docs/EXPERIMENTS.md` X12); `agent_system` v4 with citations #81; RAG floor kept at 0.60 (X06, #89); approve guard, and v4 meets the groundedness targets on Haiku #102. **Open (Brayan):** the LLM judge vs human labels |
| Applications | saved → applied → interview → offer/rejected, deadlines list | full journey test passes: sign in → CV → match → applied → tracker | Done: #9, e2e `tests/e2e/journey.spec.ts` |
| Daily automation | scheduled ingest + rescore + Slack digest of new strong matches; "Run now" button | idempotent: running twice adds no duplicates | Done: 15 live boards #10, normalization #11, daily job + alert #12, Block Kit digest #35; a wider Canadian board list (84 more boards on Greenhouse, Lever, Ashby and SmartRecruiters, new Ashby and SmartRecruiters adapters) measured at 2,702 unique Canadian postings with the current 15, against 463 today (#74). **Open:** turning that list on (`canada_boards.enabled` in `ingest/sources.yaml`) is a cost decision, since every new posting is extracted by the LLM. The Slack Incoming Webhook is live (a real scheduled run on Dec 8 posted 3 digests, HTTP 200); the scheduler is off by default (Run now, or `SCHEDULER_ENABLED=true`) |
| Lab (internal) | charts of evaluation metrics over time per scorer / prompt / model; LLM call stats; ingest runs | every eval run is recorded and visible | Done: CI eval job #14, #15; X19 cache tracing #37; MLflow logging for every eval command #44. rag_quality and retrieval metrics drawn per suite with plain titles and help lines (#51). **Open (stretch, Phase 2):** per-answer trace timeline (`docs/briefs/david-pending.md`) |
| Skill gaps (lite) | "skills missing across the jobs you saved" with checkboxes to pick the ones you care about | gaps cite which jobs they came from | Done: skeleton + UI #9 |
| **Cloud deployment** | a public HTTPS link the professor and classmates can open on demo day, running the same Docker images we run locally | `docker compose up -d` on one EC2 instance; stays up through Dec 10 | **Open (Alejandro):** runbook, images and `infra/deploy/demo_day.sh` ready (its `plan` dry-run passes); no instance launched yet. Free public test (Render + Neon) and the Phase 3 AWS plan (`docs/CLOUD_PLAN.md`) written, not deployed |

Built in Phase 1 beyond the table above (all Done):
- Human agreement eval: AutoCV's fit against a person's own 1-5 ratings, `python scripts/dev.py agree` (#36),
  reading real tracking sheets with half-point ratings (#42).
- Model zoo: the weighted formula against logistic regression, random forest, gradient boosting, SVM and kNN
  on the same features, `python scripts/dev.py zoo` (#44). No trained model ranks better than the formula.
- Frontend UI/UX pass (#50): light/dark theme tokens, one SVG icon set instead of emojis, 2-column Radar
  cards with filters behind one button, unknown chips that open their question in the drawer, Assistant
  sources as cards with Approve under the answer, `data-testid`s for the auto-demo. Area owner: David.
- Profile and preferences onboarding (feat/frontend-profile-onboarding): facts grouped by kind with icons, one
  compact row each, sorted by a documented importance rule (`backend/app/services/fact_order.py`), with dates
  (start/end spans and durations, issue/expiry, graduation year) read from the evidence quote and editable;
  a first-run wizard at `/welcome` (one question per screen, "Guess for me" or "I'll choose", every answer
  prefilled by `GET /v1/preferences/suggest`), opened once for real users with confirmed facts and never for
  the demo accounts; Profile keeps a short preferences summary with "Edit preferences".
- Graded preferences (#43): the title preference is abbreviation-aware word overlap or the titles' embedding
  cosine, whichever is higher; salary is a curve on the posting's yearly max ÷ the user's minimum.
- Education rules as a documented matrix (`docs/EDUCATION_RULES.md`, #40); experience gate and soft skills
  unscored (#30, #34).
- Providers for real models: native Ollama API with `num_ctx` (#27), `openai_compat` for Anthropic's endpoint
  (#33), the `LLM_CACHE` switch and safe errors (#20).
- Real-model comparison, Claude Haiku vs Sonnet: Haiku kept (`docs/EXPERIMENTS.md`, X12).

Course deliverables (all due before the Thu Dec 10 presentation):
- Each teammate's merged PRs, write-up and hardest problem, due **Tue Dec 8**: Lili #45 (open), David #46 (open),
  Brayan #47 (closed), Carlos #48 (closed). The contributions slide is checked against the Git history.
- Done: the 12-slide deck with its PowerPoint and PDF (`docs/slides`), the backup video linked in the README (re-recorded
  Dec 8 afternoon from the auto demo, 2 min 21 s) and the final report (`docs/FINAL_REPORT.md`). Open: the D2L submission.

**How we run it:** Docker Compose is the primary way (db + api + web + Caddy, one command, same
images locally and in the cloud). Laptops without Docker use the SQLite fallback for development.
**Where:** one AWS EC2 instance in `ca-central-1` (the course's cloud of choice). New AWS accounts get
USD 100–200 of Free Tier credits valid for 6 months, which covers a small instance for this project;
otherwise a t3.small costs a few dollars for two weeks. Always set an AWS Budget alarm. No-cost
fallback: Oracle Cloud Always Free (ARM), so our images must also build for arm64. The cloud has no GPU,
so the deployed app uses a free-tier API key (`openai_compat`) or a small CPU model via the optional
`ollama` profile. Its database is seeded with requirements already extracted by a real model, so the server never
extracts the whole catalog on a free tier. (The first plan seeded it with qwen3:8b; that run timed out on the
lead's GPU, and the evaluation model is now Claude Haiku. Which model seeds the cloud DB is decided at deploy time.)

**Deferred to Phase 2:** the Phase 1 stretch goals (a tailored one-page CV PDF from confirmed facts,
cross-encoder reranking). The days left before Dec 10 go to the must-haves above and the course deliverables.
Both are listed in Phase 2 below.

**Beta, opt-in: AI re-rank (feat/ai-rerank-mode, 2026-12-07; moved here from Phase 2).** Off by default twice:
the server switch `LLM_RERANK_ENABLED` and each user's Profile choice "Order my matches: Rules / AI re-rank".
The rules stay the source of truth: gates decide what is hidden and the weighted fit decides Strong/Possible;
an LLM judge only re-orders the top 50 shown jobs and adds a "Why first (AI)" line with a quote from the
posting. Judgments are cached per profile summary, posting text, prompt version and model, so a reload costs
nothing. Why: in search3 a Claude judge's top 15 held 15 jobs worth applying to against 10 for the rules (that
judge saw all 462 postings; this mode sees only what the rules show, see `docs/EXPERIMENTS.md`, "AI re-rank").
Still Phase 2: a per-user daily budget, letting the judge see on-target jobs the rules call weak, and a nightly
batch of only new postings.

**Deferred: salary (#49).** Extract stated pay into requirements, a labelled estimate when it is missing, ask
the user's minimum, show pay on cards with a stated/estimated badge, a salary filter. After the Phase 1
must-haves; owner to be decided. Stated pay already counts in the preferences score (#43).

### Phase 2 — Apply faster (after Dec 10; for our own use)

Everything in Phases 2 to 4 is **Deferred: not built**. The PR that wrote each idea into this plan is named
where there is one; none of them changed code.

Tailored CV and cover letter (PDF/DOCX) built only from confirmed facts, every bullet linked to a fact. An application
prep package for each job: answers to common questions, which get saved as reusable facts once you approve them. **Optional auto-apply**: Playwright
fills forms on a mock portal first, then on permitted real portals; it pauses for missing answers,
CAPTCHA or MFA and submits only after you approve that exact form. Status tracking from email
(read-only Gmail) and portal checks. Deadline export to calendar (ICS). More sources: the Job Bank
open-data CSV (Open Government Licence - Canada; monthly, no job descriptions, so wage and location context only)
and Adzuna (free key). **Learned ranker (moved here from Phase 1, #4):** thumbs up/down and application outcomes become each
user's own training labels; a logistic regression over the same signals learns *that user's* weights,
starting from the Phase 1 formula and only replacing it once it beats it on that user's held-out clicks. The
model zoo (#44) backs the move: on today's 64 labelled pairs no trained model ranks better than the formula.

**Career-switch mode (#28).** Today a low skill match only changes gates and titles, so someone moving into a new
profession (an accountant who wants to become a nurse) sees nothing useful. Preferences get a "Target career"
switch: target titles decide which jobs are shown, ahead of skill coverage. A separate **Stretch** tab lists jobs
in the target profession, ordered by how close they are to reachable, each with an honest gap card: missing
must-haves, required licences or registrations (for example a BScN, NCLEX-RN and registration with the
provincial regulator for an RN), degree and years. Labels still mean "fit as described"; the Stretch tab is a
separate view, so the matching evaluation does not change.

**Fact memory from chat (#28).** Facts already have `valid_until`. From chat, the user can say "remember I got AWS
certified", "remove the Spanish tutor job" or "my permit ends Sep 2027", and the agent proposes the add, update or
retire as a diff the user approves; nothing is stored without that approval. Each fact keeps `created_at`,
`updated_at`, its source (CV, chat or form answer), its evidence quote, and `valid_from`/`valid_until`.
Retired facts stay as history and are only deleted if the user asks for a purge. A fact about to expire triggers a
reminder ("Your CCNA expired in Nov 2026: update the CV wording?"). Matching uses only facts valid today. Two
evals: the agent never stores a fact the user didn't approve, and a retired fact never reaches a generated CV.

**Target seniority preference (#31).** Next to target titles, a multi-select of the levels the user wants: intern,
co-op, new grad, junior, mid, senior. The experience gate (#30) answers "can I do this job?"; this answers "do I
want a job at this level?". Postings outside the chosen levels get a preference penalty in the fit. That is never a
gate, so a 5-year developer looking for internships still sees a senior role they qualify for, lower down. The
exception, intern-only postings for someone who isn't a student, is handled by the student-status gate below. It
comes from a comparison on 158 real postings: the senior roles left as "strong" met the stated years, and the user
rated them low only because they were targeting internships.

**Skills or direction (one onboarding choice, #39; chip sources #41).** Fit today only measures "what I can do". One member's own job
ratings mix skill fit with interest, roughly 0.6 skill + 0.4 interest, so roles that match someone's strongest skills
but not the career they are moving into (web and full-stack roles for someone moving into ML/LLM work) rank as high
as the roles they want. The user never sees or moves a weight. Onboarding asks one question with three big buttons,
one tap, changeable later in settings:
- "Jobs I'm good at": skills-led;
- "A mix": the default;
- "Where I want to go": direction-led, for career switchers.

Interest themes are picked as chips on the next screen ("AI/agents", "data", "web dev"...), plus "Never show"
chips ("ads", "gambling"). Chips come from three sources, and every one ends as a chip the user confirms with one
tap, never a number:
- onboarding: "What kind of work do you want next?" with suggested chips;
- the assistant: from a short chat ("I'd like to move into AI agents") it suggests chips, shown as suggestions
  until the user taps them, never applied silently;
- the confirmed fact sheet: skills, projects and past titles from the CV give a starting set.

"Never show" chips come from the same three sources the same way. Internally
`fit = w·skill_fit + (1−w)·direction_fit`, where `skill_fit` is today's weighted fit and `direction_fit` is how similar the posting is to the chosen themes and target titles; `w` is
0.8 / 0.6 / 0.4 for the three buttons. A "Never show" theme lowers `direction_fit` as a penalty, never a gate.
No number appears anywhere in the UI: the job card explains in plain words, for example "Strong at this, but it's
web dev, not AI". This sits next to two items above: career-switch mode decides which jobs are shown and adds the
Stretch tab, and the target seniority preference covers level; this choice covers field and kind of work inside
the normal ranking. Measured with the human agreement eval (`evals/agreement.py`, `python scripts/dev.py agree`):
`combined_fit` Spearman before and after, plus the false-strong count.
**Status:** the onboarding wizard asks the three-button question and stores the answer
(`preferences.fit_focus`); the target-titles step offers suggested chips from the fact sheet and the catalog.
**Built (feat/ml-direction-fit, 2026-12-07): `direction_fit` from target titles and the level they name**
(`ml/direction.py`): direction = 0.6 x best title similarity + 0.4 x level match (same level 1, one away 0.5,
two away 0; a target title that names a level only counts for jobs within one level of it); fit = w x weighted
fit + (1 - w) x direction with w from `fit_focus` (null = skills, the owner's decision). Two caps, never gates: a
job two levels above the level your target titles name, or one whose title is unlike all of them, can't be Strong;
the card's third reason says which. A user with no target titles gets exactly the old fit. On one real job
seeker's 462 postings the top 15 went from 0 yes / 7 possible / 8 no to 0 / 9 / 6 with the default and 0 / 10 / 5
with "Where I want to go", ML internships first; numbers and trade-offs in `docs/EXPERIMENTS.md` ("Direction
fit").
Theme chips, "Never show" chips and assistant-suggested chips are not built, and the target seniority
preference (#31) is still read from the target titles' level words, not asked.

UI rules for this and every AutoCV onboarding screen (`docs/UI_PRINCIPLES.md`): one decision per screen; at most
3-4 options (G5, Hick's law); big tinted buttons (G3) with short labels whose first word carries the meaning (G7);
EN/ES copy; a short spotlight tour on the real elements, never slides (G8); and the UI audit
(`python scripts/contrast_audit.py` plus screenshots as in `docs/ui-audit/`) run before a UI PR merges.

**Student-status gate (#29).** Real internship postings set rules that no gate reads today: enrolment in one named
program, a graduation window ("graduating between Dec 2027 and Summer 2028"), terms left after the internship,
"must be returning to school", co-op-program only, or "current PhD; exceptional non-PhD considered". The
current authorization gate only covers citizenship, clearance and held permits. Requirement extraction gets a
`student_requirements` block (program, school, degree level, graduation window, terms remaining, co-op only),
and it is matched against timed profile facts: program, school, expected graduation, co-op terms, break terms.
**It is not a hard FAIL by default:** FAIL only when the posting states it as a must ("only open to", "must be
enrolled"). Softer wording ("preferred", "typically", "exceptional candidates considered") and any missing
profile fact give UNKNOWN, with an "ask the recruiter" reason that quotes the line.
**Partly built (feat/ml-direction-fit):** an education fact whose end date is after today makes the user a
current student (`docs/EDUCATION_RULES.md` rows H9-H13), so "currently pursuing a Bachelor's or Master's" passes
for a dated degree student; a graduate-certificate student passes it only with `degree_strictness="aim_high"`
(row M8) and is asked under the default. The `student_requirements` block, graduation
windows ("graduating between Dec 2027 and Summer 2028"), terms left and co-op-only rules are not built.

**"Show jobs where I'm missing the required degree" filter (frontend, #40).** A required degree above the user's is
an education FAIL (`docs/EDUCATION_RULES.md`), so those jobs are hidden like any blocked job. One plain filter
toggle on the feed, OFF by default: "Show jobs where I'm missing the required degree" / "Mostrar empleos donde me
falta el título requerido". When it is on, those cards show a red badge "Degree required: you have X" (the
education gate's reason). No numeric penalty: the fit is unchanged. The data side already exists:
`GET /v1/jobs/feed?include_blocked=true` returns FAIL-gated jobs with their `match.gates`, so the frontend keeps
the jobs whose only FAIL gate is `education` and drops the rest. No backend or contract change; a server-side
filter on the gate name is only worth adding if the feed cap starts hiding them.

**Timed immigration and availability facts (#29).** These are new fact kinds:
- the study permit, with its off-campus hours cap during sessions and no cap in scheduled breaks;
- co-op work-permit status;
- required co-op windows (for example May 10 to Aug 20, 2027);
- break terms;
- PGWP eligibility from a date;
- permit expiry.

For each job's start date the matcher works out one of: full-time OK, capped hours, only as an approved co-op
placement, or only after the PGWP. The card shows it ("Starts May 2027: must be your approved co-op
placement"). This is always labelled "not legal advice", with the source of each rule.

**Fact freshness (#29).** Beyond `valid_until`, each fact kind has a freshness rule:
- skills and tools fade slowly unless used recently;
- certifications have hard expiry dates;
- "currently enrolled", "open to relocate" and availability need re-confirming every few months.

A stale fact loses weight in matching and triggers a "still true?" prompt. It is never silently deleted; it stays
in the history with its timestamps.

**Employer verification and direct apply (#29).** A research step runs for each posting:
- Is the employer real? The domain resolves to a real site, its careers page or ATS board exists, and there is
  registry or funding news.
- Is it an agency, lead-gen or ghost job? Signals: near-duplicate titles across posts, no ATS, a domain that only
  redirects. One real example had an empty redirect domain, no board, and four copy-paste "Easy Apply" posts.
- Can the same job be found on the employer's own ATS? If so, that link is used to apply.

The card shows a trust badge (verified employer / agency / unverified) with the evidence links.

**Closed-job checker (#29).** Today `ingest/lifecycle.py` marks a posting `gone` after 2 missed successful fetches, and
a passed deadline is a gate. Instead of plain `gone`, the status gets a reason:
- `closed_early`: removed before its stated deadline;
- `deadline_passed`;
- `removed`: no deadline, two misses;
- `filled`: the posting or its ATS says it is filled or no longer accepting applications;
- `reposted`: the same job under a new id, linked by repost lineage.

Each status keeps a timestamp and its evidence: the last-seen date, the ATS response, or the quote.

Jobs the user saved or applied to also get a **detail-page recheck**: the job URL itself is fetched daily for
saved jobs and weekly for applied ones. This is needed because some ATSs drop a job from the board list before its
page returns 404. A 404/410 and "no longer accepting applications" text count; a failed fetch never counts.

What the user sees:
- A saved job that closes sends a notification ("Closed early: removed 9 days before its Dec 18 deadline").
- An applied job that closes stays in the tracker as "posting closed, application still pending", never deleted.
- The radar hides closed jobs by default, with a "show closed" toggle.
- A "too late" badge appears when the deadline is under 24 hours away or has passed.

The Lab reports how often jobs close early and the median days open per source. That feeds "apply within N days"
advice. Prior art: the lead's own job tracker already raises gone/lost/missed-deadline alerts, and its rules are a
reference.

### Phase 3 — Always on (cloud)
Same code, different adapters: Docker images on EC2/ECS, managed Postgres, S3 for raw CVs, a
queue with workers for ingest and browser runs, per-user schedules, budgets and usage limits, hosted
for a few real users. Target architecture and cost: [CLOUD_PLAN.md](CLOUD_PLAN.md).

**Profiles for other people (#28).** One account manages several people, for a career counsellor, a family member or a
co-op office. Each profile has its own CV, facts, preferences and consent; a profile switcher picks the active one.
Profiles never see each other's data, and the account owner can export or delete one profile on its own. An audit
log records who changed what, and when.

### Phase 4 — Grow (hardest, last)
Learning module: skill gaps → you pick skills → roadmap with prerequisites → resources → RAG tutor
→ assessment (80% overall, 60% per concept). Market insights (skill demand by role/region with
sample sizes), vocation discovery.

**Career-path research agent** (#28; feeds the Phase 2 Stretch tab and the learning roadmap). Given a target profession
and province, it finds the regulator, the licence and exam, the education route, typical time and cost, and pay
ranges. Every claim is linked to its source and has a trust label.

---

## 2. Phase 1 schedule (what is left)

The skeleton went up on Dec 2-3 and the build ran Dec 3-6; the original day-by-day plan for those days is
retired. Course format: a 12-minute presentation plus 5 minutes of Q&A, at most 12-13 slides, a team
contributions slide checked against the Git history, and a backup video linked in the README.

| Day | Plan | Owner | Proof |
|---|---|---|---|
| **Sun Dec 6** | Docs match the code and the decisions; teammate issues #45-#48 opened | Alejandro | this plan, the issues |
| **Mon Dec 7** | Cloud deploy (needs the lead's AWS account), Google OAuth client (Slack webhook done); final eval tables | Alejandro | public URL answers `/health` |
| **Tue Dec 8** | Teammates' PRs, write-ups and hardest-problem answers (#45-#48); slides; David records the 3-minute video; fresh-laptop test by someone who didn't build the setup; rehearsal | everyone | video linked in README |
| **Wed Dec 9** | Fixes only; contributions table regenerated (`docs/slides/contributions.md`); rehearsal #2; **D2L submission due 11:59 pm** (repo link + slides; team target 18:00) | Alejandro submits | submitted |
| **Thu Dec 10** | Presentation from a local run, with the recorded video as the backup (no cloud launch) | everyone | — |

---

## 3. Team and ownership

| Person | Area | Owns | Speaks on |
|---|---|---|---|
| **Alejandro** | Lead, integration, data ingestion, evaluation platform, deployment, LLM layer | `ingest/`, `evals/` (framework + history), `infra/`, `scripts/`, `.github/`, admin + evals routers, README; LLM providers, embeddings, redaction, extraction and the prompt loader (`ai/llm.py`, `ai/embeddings.py`, `ai/redact.py`, `ai/extract.py`, `ai/prompts.py`, `prompts/cv_extract.*`, `prompts/job_extract.*`) | problem, architecture, deployment |
| **Carlos** | Backend + database + auth | `backend/app/` (models, schemas, migrations, auth, profile, jobs feed, analyze, applications, feedback) | backend, data model, privacy and harm |
| **Lili** | Matching + ML | `ml/` (gates, scorers, learned ranker), `data/taxonomy/`, `data/labels/`, matching eval suite | scorers comparison, threshold, explanations |
| **Brayan** | AI assistant; AI validation and metrics | Assistant: `ai/agent.py`, `ai/tools.py`, `ai/rag.py`, `prompts/agent_system.*`, `prompts/rag_answer.*`, `backend/app/routers/agent.py`, the assistant safety rules (`CONTRACTS.md` §8). Validation: `ai/judge.py`, `prompts/judge_*`, the extraction, retrieval, rag_quality, agent and judge_agreement eval suites, AI metrics reporting | assistant, RAG, AI results, judge |
| **David** | Frontend + UX | `frontend/`, `tests/e2e/` | drives the live demo, UX choices |

**Scope change (Dec 6).** Brayan's area is the AI assistant plus AI validation and metrics. The other LLM
items first listed under him moved to Alejandro, who had already merged most of them: providers (#20, #27,
#33), extraction prompts v1→v3 and v4 (#24, #34), redaction and embeddings. Assistant work already merged
(#19, #21, #23, #26) stays in Brayan's area as the starting point. Details in `docs/briefs/brayan.md`.

Everyone: labels pairs blind (done: 96 annotations each, 480 in all, #145), reviews PRs, writes their README section and their slide, adds their entry to `AI_USE.md`, and
can answer questions about any part.

**Review ring** (every person must have reviewed PRs and must review others): Alejandro → Carlos → Lili
→ Brayan → David → Alejandro. A PR that touches a shared contract also needs the contract owner's
review (see `CONTRACTS.md`). What happened instead (21 of 146 merged PRs reviewed, none by a teammate other than
Alejandro) is in `docs/FINAL_REPORT.md` §7.1.

**One agent per person.** Each of us runs our own coding agent, on our own laptop, in our own clone, with our own
`git config user.name` / `user.email`. That's what makes everyone's commits and PRs real, and the course grades
exactly that. Turn off AI co-author trailers; we disclose AI use in `AI_USE.md`. Read what your
agent writes: anyone can be asked about any file.

---

## 4. Matching: why "cosine" is only one of the signals

**Key fact:** with L2-normalized embeddings, cosine similarity, dot product and Euclidean distance give
**the same ranking**. Swapping the similarity formula on the same vectors changes nothing. What
actually changes results is *what* we compare and *how we combine signals*. So Phase 1 implements
several scorers side by side, and the evaluation picks the winner:

| Scorer | Idea | Good at | Weak at |
|---|---|---|---|
| `skill_coverage` | share of must-have skills the user has (taxonomy aliases) | exact requirements, explainable | synonyms not in the taxonomy |
| `jaccard` | overlap of skill sets | simple baseline | ignores must vs nice |
| `tfidf_cosine` | lexical similarity, with/without stop words | exact terms like `C#`, `P.Eng.` | meaning |
| `bm25` | standard keyword ranking | exact terms, length-normalized | meaning |
| `dense_cosine` | whole profile vs whole posting embedding | meaning, transferable skills | one long text blurs details |
| `maxsim` | each must-have → best matching confirmed fact, averaged (late interaction) | "do I have evidence for *each* requirement?" | needs good facts |
| `hybrid_rrf` | reciprocal rank fusion of BM25 + dense | robust across professions | less explainable |
| `weighted` | category scores: skills/duties 40, experience 15, location 15, education 10, domain 10, preferences 10 (graded title similarity and salary curve, #43), unknown ≠ 0 | transparent | hand-tuned weights |
| `learned` (**Phase 2**) | logistic regression over all the signals above + gate flags, trained per user from 👍/👎 | personal weights | needs each user's clicks; on today's labels it doesn't beat `weighted` (#44) |
| AI re-rank (**beta, opt-in**) | `rerank_judge` prompt orders the rules' top 50 shown jobs; score + reason + quote | reads a posting the way a person does | cost, latency on first load; never hides a job or changes a label |
| LLM fit judge (top + borderline jobs only) | `judge_match` rubric prompt; checked against the rubric labels (the team's labels exist since #145; the judge has not been re-run on them) | nuance, a readable reason | cost, bias: never overrides a FAIL |

**Phase 1 decision: the ranker is the `weighted` formula.** It is deterministic (same input, same
answer), explainable category by category, needs no training data, and is the weighting of factors we
proposed to the professor. Every other scorer is reported next to it in the Lab, and experiment X20
compares it with letting an LLM decide everything. The model zoo (#44, `docs/EXPERIMENTS.md`) checked other
model families on the same 13 features: none ranks better (random forest ties, nDCG@10 0.903 vs 0.905 before #75, 0.903 after it); trained
3-class models label strong / possible / not better (macro-F1 0.85-0.91 vs 0.70) because they learn the
cut-offs, which says the hand-set thresholds are the weak spot. Real-model check (Claude Haiku extraction, 158
postings scored by a job tracker's own formula, not by a person): all 6 strong labels were scored 2 or lower for
skills; #70 then made Strong need skill evidence (70% of the listed skills).

**How we compare them** (matching suite in the Lab): precision@5 and @10, nDCG@10, MRR, PR-AUC, and the
**false-exclusion rate per profession**, which is the share of truly fitting jobs we hid. That last one is how we
measure "the mechanical engineer doesn't get software jobs, but the career changer isn't blocked either".
The feed's threshold is chosen on a validation split and frozen. The test split is evaluated once.

**Labels (evaluation only in Phase 1):** 200 user–posting pairs (20 synthetic profiles × 10 professions,
including near misses and career changers). Each person labels 40 **blind** (no scores visible) using the
1-page rubric in `data/labels/README.md`; 40 pairs are labelled twice for Cohen's kappa. They are the
answer key for the matching suite and for checking the LLM fit judge. They do not train anything in
Phase 1. Never generate labels with our own scorer or an LLM: we would only be measuring agreement with
ourselves. **As collected (#145):** 400 pairs on 50 synthetic profiles, 96 annotations per person (480 in all),
80 pairs labelled twice (92.5% raw agreement, Cohen's kappa 0.654), 6 disagreements adjudicated (#88); the split
is by posting (189 DEV / 151 TEST active pairs), and the TEST half was scored once with frozen thresholds.

---

## 5. Evaluation platform ("the Lab") and how improvement is tracked

Every evaluation run — a scorer, a prompt version, a model, a retrieval setting — produces an `EvalRun`
row (suite, variant, dataset hash, git sha, metrics). Runs are appended to `evals/history/runs.jsonl`
(committed, so Git shows the history) and stored in the DB for the Lab page's charts.

| Suite | Measures | Owner |
|---|---|---|
| matching | P@5, P@10, nDCG@10, MRR, PR-AUC, false exclusions per profession, per scorer; precision/recall/F1 of the strong and shown thresholds | Lili |
| extraction | field accuracy, must/nice skill precision, recall and F1, JSON validity rate, per prompt version | Brayan |
| retrieval | precision@5, recall@5, context precision, MRR, nDCG@5 for RAG queries; no-match correctness | Brayan |
| rag_quality | groundedness, claim-level faithfulness, unsupported claim rate, answer relevancy, citation rate (LLM-as-judge) | Brayan |
| agent | answer accuracy, tool accuracy, no-match accuracy, injection resistance, p95 latency, per prompt version | Brayan |
| judge_agreement | Cohen's kappa of the LLM judge vs the rubric labels (not yet re-run on the team's labels from #145) | Brayan + Lili |
| human agreement (`dev.py agree`, not a suite) | Spearman and false strong vs one person's own 1-5 ratings; private CSV passed on the command line | Alejandro |
| model zoo (`dev.py zoo`) | weighted vs trained model families, out-of-fold, mean ± std over 5 seeds | Alejandro |
| LLM ops (live) | calls, errors, latency, tokens, cache hits by purpose and prompt version | Alejandro |
| user feedback (live) | 👍/👎 on matches and answers → future labels | Carlos |

**Experiments against a baseline:** `evals/experiments.yaml` registers 20 experiments (scorers, embeddings,
retrieval, prompt versions, models, agent loop guards, context trimming, guardrails, chain of thought and
self-consistency for the judge, borderline adjudication, cache, and LLM-decides-everything vs our formula). `python scripts/dev.py exp --id X01` runs
one and writes a before/after table. Once `mlflow` is installed (`requirements-extras.txt`), every eval command
logs to a local, git-ignored MLflow store (#44): `mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`;
`python scripts/dev.py backfill` imports older `runs.jsonl` lines. Details, owners and the metrics glossary are
in `docs/EXPERIMENTS.md`.

**PR rule:** a PR that changes a prompt, a scorer, a model or retrieval settings must paste the
before/after `python scripts/dev.py eval` table. That's how "the model got better" becomes evidence
instead of a claim.

**LLM-as-judge, used carefully:** it grades agent answers against expected answers when exact matching
is too strict, checks RAG faithfulness (is each claim supported by a cited chunk?), and optionally reviews
borderline matches. Mitigations for known judge biases: a written rubric with few-shot anchors,
temperature 0, a different or stronger model than the generator when available, and agreement with humans
(kappa) reported. Deterministic checks always run first. The judge is never the only evidence.

---

## 6. LLM options (each person chooses; the code is the same)

| Option | `.env` | For whom |
|---|---|---|
| Fake (default) | `LLM_PROVIDER=fake` | tests, CI, building UI and logic without any model |
| Small local | `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:0.6b` or `qwen3:1.7b` | laptops without a GPU; expect weak JSON, good enough for wiring |
| Strong local | `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:8b` | needs a GPU; on the lead's GPU it timed out on part of the 175 real postings, so it is not the evaluation model |
| Your own API key | `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | anyone with OpenAI / Groq / Gemini / OpenRouter keys (Groq and Gemini have free tiers). **The real-model evaluation uses Claude Haiku this way** (Anthropic's endpoint, `LLM_JSON_MODE=false`, `LLM_SEND_TEMPERATURE=false`, #33) |
| Your coding-assistant CLI | `LLM_PROVIDER=cli`, `LLM_CLI_COMMAND="claude -p"` (or your tool's equivalent) | slow, dev only, no key needed if you already have the CLI |

Synthetic data only in every option. Requirements extraction runs once per posting and is cached, so a
weak laptop can reuse a database seeded on a stronger machine.

**Model choice (2026-12-06): Claude Haiku.** Compared with Claude Sonnet on every eval suite, Sonnet was not
clearly better (in the first run it was also about 50% slower at p95; in the re-run after #57 it was 8.6 s vs
Haiku's 9.7 s) and cost about 13 times more; Sonnet's strong labels were fewer and truer. Numbers and caveats:
`docs/EXPERIMENTS.md`, X12.

---

## 7. Prompting techniques from the course, and where they live

| Technique | Where |
|---|---|
| Prompt anatomy: role, task, context, examples, format, constraints | every file in `prompts/` |
| Few-shot examples | `cv_extract`, `job_extract`, `judge_*` |
| Structured output + Pydantic validation + one retry | `ai/llm.py` for every JSON prompt |
| Long document first, question last; XML tags around context | `rag_answer`, `job_extract`, agent context |
| RAG: restrict to context, cite chunk ids, "say you don't know" | `rag_answer`, the no-match rule |
| Step-by-step reasoning, kept out of the user-visible answer | `judge_match` (reasoning field, then verdict) |
| Query rewriting before search (**Deferred**: X09 is `planned`, not built) | `search_postings` tool |
| Hybrid search (BM25 + vectors), reranking | `hybrid_rrf` scorer; cross-encoder rerank **Deferred** to Phase 2 |
| Agentic RAG: the model decides when to retrieve | agent tool choice |
| Temperature 0, caching, validating every JSON before loading | `ai/llm.py`, ingest pipeline |
| LLMOps logging: latency, tokens, errors, per prompt version | `llm_calls` table + Lab |
| PII redaction before a model sees text | `ai/redact.py` for CV text |
| Prompt versions compared in Git with an eval table | `prompts/*.vN.md` + `prompts/CHANGELOG.md` |
| Keep test questions out of anything used for tuning | eval datasets vs few-shot examples are separate files |

---

## 8. Course checklist → where it's satisfied

| Requirement | Where | Owner |
|---|---|---|
| Web UI, ≥ 3 screens calling the API | 5 screens + assistant | David |
| ≥ 5 API endpoints with validation and clear errors | 32 routes under `/v1`, `{code, message, trace_id}` | Carlos |
| Database with a schema we can explain | Postgres/SQLite, schema diagram | Carlos |
| Model with baseline, train vs test, metric, threshold, error analysis | scorer comparison (X01) + model zoo with out-of-fold CV (#44); threshold calibration on DEV, one TEST run and error analysis on the team's labels (#145); trained scorer on those labels, no gain (X25, #152) | Lili (+ Alejandro for the zoo) |
| Prompts in files, ≥ 3 versions | `agent_system` v1-v4, `cv_extract` v1-v6, `job_extract` v1-v4 + `prompts/CHANGELOG.md` with fake and real-model scores | Brayan (agent), Alejandro (extraction) |
| Agent choosing between ≥ 2 tools, showing which and why | 5 tools, tool chips in UI | Brayan + David |
| RAG with visible sources and a no-match rule | `search_postings` + `rag_answer` | Brayan |
| Alerts or automation | daily scheduler + Slack digest | Alejandro |
| Runs locally from README in a few commands | `scripts/dev.py setup / db / dev` | Alejandro |
| Branches, PRs, ≥ 8 tests in CI, no secrets | almost every change through a PR into `main` (by convention: GitHub branch protection needs a paid plan on a private repo; four commits reached `main` without a PR, see `docs/slides/contributions.md`); 1892 tests pass in the local gate (`python scripts/dev.py test`, Dec 8), and every eval suite ran in CI until it was paused on Dec 7; `.env` ignored | everyone |
| `/health`, error logging | `routers/health.py`, trace ids | Carlos |
| Show where an AI answer came from / how sure | sources, confidence, "fit, not hiring probability" | Brayan + David |
| Explain one way it could harm a user + what we built | README "Known limits" (done) | Carlos |
| `AI_USE.md` with one case the AI was wrong | everyone adds a line | everyone |
| 15–20 agent test questions, two worst failures + fix | agent suite (18), `prompts/CHANGELOG.md`; real-model run done (X12) | Brayan |
| README sections, workflow diagram | README, `docs/ARCHITECTURE.md` (done, #38) | Alejandro |
| 12-minute presentation + 5 minutes Q&A, 12-13 slides | `docs/slides/OUTLINE.md` | Alejandro + all |
| Team contributions slide, checked against the Git history | `docs/slides/contributions.md`, issues #45-#48 | Alejandro + all |
| Backup video linked in the README | README "Slides and demo video": done, re-recorded Dec 8 afternoon from the auto demo (2 min 21 s) | Alejandro |
| D2L submission, Wed Dec 9 11:59 pm | repo link + slides | Alejandro |
| Bonus: cloud URL, Docker, monitoring view, AI failure write-up | Docker, the Lab + MLflow and `AI_USE.md` are done; the cloud URL is open (EC2 not launched) | Alejandro |

---

## 9. Risks

| Risk | What we do |
|---|---|
| Weak laptops / small models give bad JSON | fake provider for building; schema validation + retry; a demo DB seeded once by a real model; anyone can use a key |
| Merge conflicts in shared files (`models.py`, `schemas.py`, router registration) | contract owners merge first; small PRs; additive changes only |
| Leakage in the ML evaluation | blind human labels; split by posting; threshold on validation; test once |
| Live sources change or rate-limit | fixtures always work; failed fetch is never a "gone" signal; "Run now" falls back to fixtures |
| A wrong "Blocked" hides a job from a career changer (harm) | gates quote the posting; UNKNOWN ≠ FAIL; "I meet this" override; false exclusions measured |
| A score is read as a hiring chance (harm) | "fit, not hiring probability" on every detail view; no protected attributes in features |
| Prompt injection inside a posting | posting text wrapped as data; injection cases in the agent suite; writes need approval |
| Demo failure | local run + recorded video (no cloud launch before Dec 10) |

## 10. Decisions taken (don't reopen without a reason)
Name *AutoCV Calibrada* · React+Vite+TS / FastAPI / Postgres+pgvector (SQLite fallback) ·
Docker Compose as the primary run path and a cloud deployment on EC2 in Phase 1 · fastembed bge-small ·
provider-agnostic LLM layer · plain-Python agent · Google sign-in + demo users · Greenhouse/Lever +
fixtures as Phase 1 sources (no LinkedIn scraping) · Phase 1 ranker = the weighted formula (deterministic), with
the learned ranker in Phase 2, trained from each user's 👍/👎 (confirmed by the model zoo, #44) · a required
higher degree is a FAIL unless an exception in `docs/EDUCATION_RULES.md` applies (#40) · preferences are graded,
not pass/fail (#43) · real-model evaluation on Claude Haiku via `openai_compat` (Sonnet compared, not kept) ·
salary as a feature after the Phase 1 must-haves (#49) · Brayan owns the assistant plus AI validation and
metrics; the LLM layer is Alejandro's (#41) · auto-apply in Phase 2 behind approval · learning module in Phase 4 ·
AI re-rank is beta and opt-in (server switch + user choice), re-orders only, never gates or labels.
