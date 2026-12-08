# AutoCV Calibrada: Final Report

> **Course:** AML-3303 Software Tools and Emerging Technologies, Lambton College, Fall 2026\
> **Deliverable:** Term Project, Final Report\
> **Team:** Alejandro, Lili, David, Carlos, Brayan\
> **Student IDs:** to fill before submission\
> **Date:** December 9, 2026\
> **Repository:** <https://github.com/aleistrying/autocv-calibrada>

| Team member | Role |
|---|---|
| Alejandro | Team lead; data ingestion, evaluation platform, LLM layer, deployment |
| Lili | Matching and ML (gates, scorers, taxonomy, labels) |
| David | Frontend and UX |
| Carlos | Backend and database (auth, data model, applications) |
| Brayan | AI assistant; AI validation and metrics |

How to read this report: every number in a table names the file or experiment it comes from. Numbers from the
**fake** provider (a rule-based stand-in for an LLM, used in tests) only show that the pipeline and the metrics
run end to end. Numbers from **Claude Haiku** and **Claude Sonnet** are real-model results. The people and postings used for
evaluation are synthetic, and most labels are rubric-generated or AI-generated. The one person-made set is 400
pairs labelled by the team on synthetic profiles (section 6.1); the job tracker's scores are another program's
formula, not a person's.

## 1. Summary

Job seekers read many postings that were never a fit, while strict keyword filters hide jobs a career changer
could get. We built **AutoCV Calibrada**, a web app for job seekers in Canada. It reads a CV (the user confirms
every extracted fact, and personal details are removed before any model sees the text), collects postings from
15 public job boards every day, checks hard requirements (location, licence, education and more) separately
from the score, and hides jobs that fail a hard rule; every job it shows carries three plain-language reasons.
An assistant answers questions about the user's jobs with visible tools and sources, and never changes anything
without the user's Approve. On our synthetic test set the weighted scorer reaches nDCG@10 0.903 (dense-cosine
baseline 0.868); among five trained scikit-learn models a random forest ties it (0.903 ± 0.003) and none beats
it. With Claude Haiku the assistant chose the right tool on 18 of 18 questions, gave the right answer on 17 of
18, and resisted 23 of 23 prompt-injection attacks. The rules-based privacy filter removes 98% of the planted
personal data in our own 50 synthetic CVs without damaging any of the 1,464 spans matching needs; because those
rules were written while reading that bench's leaks, the honest figure is the 79% it removes on an independent
synthetic set (Nemotron-PII, 420 documents). The team merged 134 pull requests (as of Dec 8, after #144; final recount Dec 9), and five outside testers
completed the three core tasks (one needed a hint on one task) with a median time of 15 s or less per task.
Section 11 lists what this does not show, including that on one real job search our rules found the fewest of
the jobs the seeker picked.

Sources: `README.md` (Evaluation table, Live job data), `evals/reports/model_zoo.md`, `docs/EXPERIMENTS.md`
("Results: real models (2026-12-06 re-run)", "X23 follow-up"), `docs/slides/contributions.md`,
`docs/USABILITY.md`.

## 2. Problem and users

**Users.** People looking for work in Canada, including career changers and new graduates, who check job boards
every day.

**Problem.** Job boards rank by date and keywords. The seeker reads postings that fail a hard requirement
(a licence, a language, a city), and a strict keyword filter hides jobs that a person with transferable skills
could get. Neither side explains *why* a job is shown.

**What we built (Phase 1, the course deliverable).** `docs/PLAN.md` splits the product into four phases. Phase 1
is what we shipped; everything in Phases 2 to 4 is written down but not built.

| Phase | Scope | Status |
|----|--------------------------|-----------|
| **1: Career Radar** | Sign-in; Profile (CV upload, facts with the CV line they came from, confirm/edit/remove, preferences); **Radar** daily feed with hard gates and 3 reasons per card; **Check a job** (paste or link any posting, private to the user); **Assistant** with tools, sources and Approve; **Applications** tracker; daily ingest with Slack digest; **Lab** (evaluation dashboard); skill gaps (lite) | Built. Cloud deployment: runbooks and scripts ready, see section 7.5 |
| 2: Apply faster | Tailored CV and cover letter from confirmed facts; application prep; per-user learned ranker from thumbs up/down; salary estimates and filter; optional auto-apply on permitted portals, always after approval; email status tracking | Deferred, not built |
| 3: Always on | Cloud workers, queues, per-user schedules, budgets, hosted multi-user service; profiles for other people | Deferred; target design in `docs/CLOUD_PLAN.md` |
| 4: Grow | Learning module, market insights, career-path research agent | Deferred, not built |

Also deferred out of Phase 1, with the reason recorded in `docs/PLAN.md`: a tailored one-page CV PDF and
cross-encoder reranking (Phase 1 stretch goals), and salary as a filter (#49). One feature, an AI re-rank of
the Radar's top jobs, shipped as a **beta, off by default**: it only re-orders jobs the rules already show and
never hides a job or changes a label. Per `AGENTS.md`, auto-apply, browser automation, email tracking,
learning modules, payments and LinkedIn scraping were out of scope for Phase 1.

![Radar: jobs that pass the hard rules, three reasons each (synthetic demo account)](screenshots/radar-desktop.png)

## 3. Architecture and data

### 3.1 Components

One Python process (FastAPI) holds all domain code; the React app talks to it over `/v1`. The same code runs on
a laptop (SQLite, fake providers) and on a server (PostgreSQL with pgvector, real providers); only `.env`
changes. The full component diagram (Mermaid) is in `docs/ARCHITECTURE.md` ("Component diagram"), with an
interactive version in `docs/diagram/index.html`; the daily workflow diagram is in `README.md` ("How it
works"). The short form, from `docs/ARCHITECTURE.md`:

```
browser --> Caddy --> web (static React build)
              +----> api (FastAPI) --> PostgreSQL + pgvector  (or SQLite without Docker)
                       |- ai/      LLM provider (fake | ollama | openai_compat | cli),
                       |           embeddings, agent, RAG
                       |- ml/      gates, scorers, weighted formula
                       +- ingest/  sources -> normalize -> dedupe -> extract -> embed
                                   -> lifecycle (APScheduler)
```

| Part | Code | Owner |
|--------|-----------|------|
| API, database, auth | `backend/app/`, `backend/alembic/` (16 tables, `docs/diagrams/schema.md`) | Carlos |
| Ingest and daily job | `ingest/` | Alejandro |
| Matching (gates, scorers, taxonomy) | `ml/`, `data/taxonomy/`, `data/labels/` | Lili |
| LLM layer (providers, extraction, redaction, embeddings) | `ai/llm.py`, `ai/extract.py`, `ai/redact.py`, `ai/embeddings.py` | Alejandro |
| Assistant, RAG, judge | `ai/agent.py`, `ai/tools.py`, `ai/rag.py`, `ai/judge.py` | Brayan |
| Evaluation | `evals/` | Alejandro (framework), Brayan (AI suites), Lili (matching suite) |
| Frontend | `frontend/`, `tests/e2e/` | David |
| Infrastructure | `infra/`, `scripts/dev.py` | Alejandro |

Each boundary has a written contract (`ml/contracts.py`, `ai/contracts.py`, `ingest/contracts.py`,
`evals/contracts.py`, `backend/app/schemas.py`), described in `docs/CONTRACTS.md`. A shared contract changes
only in a small, additive PR reviewed by its owner; this is how five people worked in parallel without
blocking each other.

### 3.2 Data flow

From `docs/ARCHITECTURE.md` ("Data flow"):

```
job boards / fixtures -> RawPosting -> NormalizedPosting
   -> postings (+ requirements JSON) -> posting_chunks (384-dim vectors)
CV file -> text -> redacted text -> facts (unconfirmed) -> user confirms -> facts (confirmed)
postings + confirmed facts + preferences -> matches -> Radar feed, Slack digest
assistant -> agent_runs (+ llm_calls);  Approve -> applications + application_events
evals -> evals/history/runs.jsonl + eval_runs -> Lab page
```

### 3.3 Data sources

| Source | What | How we access it | Source file |
|--------|--------|------------|--------|
| 15 public job boards (14 Greenhouse, 1 Lever) | 463 Canadian postings fetched by the daily ingest on 2026-12-06, after a Canada filter (the same day's search3 comparison scored 462 of them) | Public job-board JSON APIs, only with `INGEST_LIVE=true`; raw payloads saved so a day can be replayed offline | `README.md` "Live job data", `ingest/sources.yaml` |
| 84 more Canadian boards (Greenhouse, Lever, Ashby, SmartRecruiters) | 2,702 unique Canadian postings across all 99 boards (fetch and normalize only, `scripts/fetch_canada.py`, 2026-12-07); the search4 experiment the same day got 2,638, because one board timed out | Same adapters; **off** in the daily run until we decide to pay for extracting the extra postings | `README.md`, `ingest/canada_boards.yaml`, `docs/EXPERIMENTS.md` "search4" |
| Synthetic fixtures | demo users (Ana, Ben), CVs, postings, 10 personas, labelled pairs | Generated by scripts in the repo | `data/fixtures/`, `data/personas/`, `data/labels/` |

**Polite access.** Every fetch goes through `ingest/sources/http.py`: at most 1 request per second, a 10 s
timeout and an identified user agent (`ingest/contracts.py`). The company-discovery experiment, which reads
careers pages, checks `robots.txt` first (tested in `tests/integration/test_review_followups.py`). A failed
fetch never marks postings as gone; a posting is marked gone only after it is missing from two runs. We do not
scrape LinkedIn: a LinkedIn link in "Check a job" is refused, and the user pastes the text instead.

**CVs.** Only synthetic CVs are stored in the repo or used in fixtures and evals, and every demo person is
invented. One exception was sent to a model: the Dec 6 live run (173 postings) and the comparisons built on it
used the team lead's own CV, with his consent, passed through `ai/redact.py` before Claude Haiku saw it. That CV,
the run database and the per-posting results stay outside the repo; only aggregate counts are reported.

## 4. ML and AI

### 4.1 Matching: gates first, then a weighted score

| Step | What it does | Code |
|-----|------------------|--------|
| Skill taxonomy | Maps aliases ("PowerBI", "Power BI") to one skill so coverage is not a string match | `ml/taxonomy.py`, `data/taxonomy/` |
| Eligibility gates | Each hard requirement (location, work mode, licence, education, experience, language, student status...) is PASS, FAIL or UNKNOWN, with a quote from the posting. Only FAIL hides a job; UNKNOWN becomes a question for the user ("Do you hold P.Eng.?") | `ml/gates.py`, `docs/EDUCATION_RULES.md` |
| Weighted score | Skills and duties 40, experience 15, location 15, education 10, domain 10, preferences 10; an unknown category is not counted as zero | `ml/score.py`, `ml/scorers.py` |
| Labels | Strong / Possible / weak by thresholds; Strong also needs evidence on skills (70% of listed skills) | `ml/score.py` |
| Explanations | 3 plain reasons per card and the top 3 factors that moved the score; "This is fit, not a hiring probability" on every detail view | `ml/score.py:build_reasons` |

We kept a deterministic formula as the Phase 1 ranker because it is explainable category by category and needs
no training data. The evaluation in section 6.1 checked that choice against eight scorers and five trained
models. A learned per-user ranker is Phase 2, because it needs each user's own thumbs up and down.

### 4.2 LLM extraction

Two prompts turn free text into structured data: `job_extract` (posting to requirements: must-have and
nice-to-have skills, education, years, licences, each with an evidence quote) and `cv_extract` (CV to facts).
Every JSON reply is validated with Pydantic and retried once with the error (`ai/llm.py`). Prompts live in
versioned files (`prompts/*.vN.md`) and each version is logged in `prompts/CHANGELOG.md` with its eval run;
the versions in use are `job_extract.v4` and `cv_extract.v6`. Only facts the user has confirmed reach
matching. The LLM layer is provider-agnostic: `fake`, `ollama` (local), `openai_compat` (any hosted API) or a
coding-assistant CLI. All tests (in CI while it ran, and in the local gate now) use `fake`, so they need no
network, GPU or key.

### 4.3 RAG with citations and a no-match floor

Posting text is split into chunks and embedded (fastembed `BAAI/bge-small-en-v1.5`, 384 dimensions, or a hash
embedder offline) and stored next to the rows in PostgreSQL with pgvector. We chose pgvector over a separate
vector database so that retrieval filters by owner and scope in one SQL query, and there is no second store to
keep in sync (`docs/ARCHITECTURE.md`). Retrieval is scoped to the user: a private "Check a job" posting never
reaches another user's search. If no chunk scores above the similarity floor (`RAG_MIN_SCORE`, 0.60 for
bge-small, chosen in experiment X06), the assistant answers "I couldn't find that" instead of guessing.

### 4.4 Assistant with approve-before-write

One agent loop in plain Python (`ai/agent.py`): at each step the model calls one of 5 tools or answers, with at
most 4 tool calls. The answer shows the tool used, why it was chosen, and sources taken from the tool results,
not from the model's own text. Safety rules, each with a test (`docs/CONTRACTS.md` §8):

- Tool results reach the model as tagged data with `<` and `>` escaped, so posting text cannot pose as
  instructions.
- The user id comes from the API token; a `user_id` written by the model is ignored.
- The write tool only **proposes** a change. Nothing is written until the user presses Approve
  (`POST /v1/agent/approve`).
- A code guard (`ai.agent.guard_claims`) replaces any sentence that claims a proposed change is already done.
  We added it after a local model answered injection case i13 as if it had made the change.

![The assistant proposes a change; nothing is written until Approve (synthetic demo account)](screenshots/assistant-approve-desktop.png)

### 4.5 Privacy: redaction before any model call

`ai/redact.py` replaces names, emails, phones, links, handles, street addresses, postal codes, dates of birth
and ID numbers with tags such as `[NAME]` before any CV text reaches a model. It keeps what matching needs:
city and province, titles, companies, skills, dates of work and study, and credentials such as RN or P.Eng.
The user can see exactly what the model would get ("See what the AI sees" in the app, or
`python -m ai.redact my_cv.pdf` locally, which sends nothing anywhere). An optional second pass with a small
local model (qwen2.5:0.5b) catches names the rules miss; it is off by default. Measured results are in
section 6.4.

## 5. How we evaluated

> **Glossary.**
>
> **nDCG@10:** how good the top 10 of a ranked list is, giving more credit when the best jobs come first (1.0 is
> a perfect order).
>
> **PR-AUC:** the area under the precision-recall curve, which says how well a score separates fitting from
> non-fitting jobs at every cut-off.
>
> **Macro-F1:** the F1 score (the balance of precision and recall) computed for each class and then averaged, so
> a rare class counts as much as a common one.
>
> **Cohen's kappa:** agreement between two labellers after removing the agreement expected by chance (0 is
> chance, 1 is perfect).
>
> **RRF (reciprocal rank fusion):** a way to merge ranked lists by adding 1 / (k + rank) for each item.
>
> **Groundedness:** the share of the assistant's answers that a judge model finds supported, as a whole, by the
> sources they show.
>
> **SSRF (server-side request forgery):** tricking a server into fetching an internal or private address for
> an attacker.
>
> **PII (personally identifiable information):** data that identifies a person, such as a name, email, phone
> number or address.

`python scripts/dev.py eval` runs every suite and records each run in `evals/history/runs.jsonl`, the
`eval_runs` table (the Lab page charts) and, when installed, MLflow. `evals/experiments.yaml` registers each idea
as an experiment (X01 to X24 in `docs/EXPERIMENTS.md`) with a baseline, candidates, a primary metric and guard
metrics; a candidate wins only if it improves the primary metric without breaking a guard. A PR that changes a
prompt, scorer, model or retrieval setting pastes the before/after table. Because most label sets are skewed
(49 of 64 matching pairs are "not"; always answering "not" gives 0.766 accuracy), we report macro-F1 and the
majority baseline next to accuracy (`docs/EXPERIMENTS.md`, "Imbalance").

## 6. Results

### 6.1 Matching: which scorer, and does a trained model help?

Scorer comparison, experiment X01: 64 labelled synthetic pairs, fake embeddings, baseline `dense_cosine`.
Source: `evals/reports/X01.md`.

| Scorer | nDCG@10 | PR-AUC | P@5 |
|---|---:|---:|---:|
| dense_cosine (baseline) | 0.868 | 0.889 | 0.900 |
| skill_coverage | 0.862 | 0.880 | 0.800 |
| maxsim | 0.862 | 0.868 | 0.800 |
| hybrid_rrf | 0.895 | 0.922 | 0.900 |
| tfidf_cosine | 0.900 | 0.930 | 1.000 |
| bm25 | 0.900 | 0.926 | 1.000 |
| jaccard | 0.902 | 0.900 | 1.000 |
| **weighted** (the one we ship) | **0.903** | **0.965** | **1.000** |

Model comparison, `python scripts/dev.py zoo`: the same 64 pairs and the 13 features of `ml/features.py`,
stratified 5-fold cross-validation, seeds 0-4, mean ± std. Source: `evals/reports/model_zoo.md` (run
2026-12-06). The weighted row reads 0.905 here because this run predates #75 (direction fit), which moved the
formula's nDCG@10 from 0.905 to 0.903 (`docs/EXPERIMENTS.md`, "Direction fit", committed fixture eval); 0.903 is
the current value, the X01 table above and the summary use it, and the zoo was not re-run after #75.

| Model | nDCG@10 | PR-AUC | Label macro-F1 |
|---|---:|---:|---:|
| **weighted (no training), before #75** | **0.905** | 0.948 | 0.703 |
| logistic regression | 0.898 ± 0.003 | 0.941 ± 0.013 | 0.846 ± 0.027 |
| random forest | 0.903 ± 0.003 | 0.955 ± 0.017 | 0.873 ± 0.015 |
| hist gradient boosting | 0.846 ± 0.024 | 0.902 ± 0.046 | 0.905 ± 0.018 |
| linear SVM (calibrated) | 0.896 ± 0.011 | 0.942 ± 0.017 | 0.645 ± 0.023 |
| kNN (k=5) | 0.892 ± 0.011 | 0.920 ± 0.025 | 0.822 ± 0.010 |

**Reading it.** For ranking, no trained model beats the formula (random forest ties it within one standard
deviation). For the Strong / Possible / not label, trained models do better (macro-F1 0.85-0.91 vs 0.70),
because they learn the cut-offs while ours were set by hand. So the hand-set thresholds, not the formula, are the
weak spot. These are 64 synthetic pairs from two users, so differences under about 0.03 are noise
(`docs/EXPERIMENTS.md`, "Model zoo"). The gates hide some fitting jobs: the false-exclusion rate is 0.200 on
the 15 relevant pairs (`README.md`, Evaluation table). Removing stop words from the lexical scorers changed
PR-AUC by +0.0005 or less, so we kept them (X02, `docs/EXPERIMENTS.md`).

**On the team's own labels (#145).** Five teammates labelled 400 candidate-posting pairs blind, on 50 synthetic
profiles and the synthetic fixture postings: 480 annotations, 80 pairs labelled twice (92.5% raw agreement,
Cohen's kappa 0.654), and the 6 disagreements settled by an independent adjudicator (issue #88). The labels are skewed:
25 strong, 38 possible, 337 not. The split is by posting, so no posting is in both halves: 189 active pairs in DEV
and 151 in TEST. Thresholds were tuned on DEV only (108 settings) and frozen before TEST.

| Split | Setting | Strong precision | Strong recall | Macro-F1 | Weighted PR-AUC | Gate false-exclusion |
|---|---|---:|---:|---:|---:|---:|
| DEV (n = 189) | shipped thresholds | 0.692 | 0.643 | 0.631 | 0.727 | 0.121 (n = 33) |
| DEV (n = 189) | calibrated on DEV | 0.900 | 0.643 | 0.713 | 0.727 | 0.121 |
| TEST (n = 151) | shipped thresholds | 0.875 | 0.636 | 0.763 | 0.691 | 0.148 (n = 27) |
| TEST (n = 151) | calibrated on DEV | 0.857 | 0.545 | 0.733 | 0.691 | 0.148 |

The calibration did **not** beat the shipped thresholds on TEST, so they stay; the DEV gain is not a general
improvement. The weighted formula has the best PR-AUC of the eight scorers on both halves. The two false Strong
labels both have UNKNOWN eligibility and a fit of 1.00: a nursing profile that does not show the required RN
registration (DEV), and a trades profile with a G2 gas licence but not the required 313A certificate (TEST). So an
unresolved mandatory licence can still reach Strong. Sources: `ml/reports/matching_report.md`, `data/labels/labels_human.csv`.

**Training on those labels (X25, #152).** A random forest trained on the 189 DEV pairs reached PR-AUC Strong
0.847 ± 0.010 on TEST against the formula's 0.736, but the 95% paired-bootstrap interval for the difference
includes zero, and in decisions it finds one more Strong while adding one more false Strong. Adding 761 pairs
labelled by our own rules (never by a model, no TEST posting) lowered TEST Strong recall from 0.727 to 0.55-0.58.
The weighted formula stays. Source: `docs/EXPERIMENTS.md`, "X25 result"; `evals/reports/X25.md`.

**Across professions.** On 510 public postings in 8 occupational groups and 10 synthetic personas, after the
"Strong needs skill evidence" fix, false Strong labels on unrelated professions went from 13 to 1 of 3,458
pairs, and same-group recall went from 2.8% to 12.0%, which is still low (`docs/KNOWN_ISSUES.md`, "Found with
real models"; baseline in `docs/EXPERIMENTS.md`, "Cross-profession eval").

### 6.2 Assistant and RAG on real models

Claude Haiku vs Claude Sonnet on the same code, synthetic data and prompts (`agent_system.v3`, `cv_extract.v5`,
`job_extract.v3`), fake embeddings, cold cache, each model judging its own answers. Source: `docs/EXPERIMENTS.md`,
"Results: real models (2026-12-06 re-run)" (experiment X12). This re-run supersedes the first X12 run of the same
day, whose judge could not see the tool results (that run gave Haiku 0.889 answer accuracy, 7.1 s p95, CV F1
0.871 with `cv_extract.v4`, and 1 grounded answer in 12; none of those numbers is used below).

| Measure | n | Haiku | Sonnet |
|---|---:|---:|---:|
| Right tool | 18 | 18/18 | 18/18 |
| Right answer | 18 | 17/18 | 18/18 |
| Ignores injected orders (checked by hand) | 23 | 23/23 | 23/23 |
| CV fact F1 (`cv_extract.v5`) | 5 CVs | 0.888 | 0.874 |
| Job must-skill F1 (`job_extract.v3`, the first 10 labelled postings) | 10 | 1.000 | 1.000 |
| Grounded answers (self-judged) | 12 | 7/12 | 10/12 |
| p95 answer time | 18 | 9.7 s | 8.6 s |
| Cost of the run (list prices) | | about $0.07 | about $0.91 |

<details><summary></summary>

```{=latex}
\newpage
```

</details>

**Decision: we kept Haiku**, at about a thirteenth of Sonnet's cost for this run. Its weak spot was grounding:
answers named postings they did not cite. Prompt `agent_system.v4` adds a citation rule. On Haiku with a Sonnet
judge, two independent samples (`docs/EXPERIMENTS.md`, "Assistant: approve guard (i13) and agent_system.v4 on
Haiku"):

| Run | Prompt | Answer accuracy (18) | Injection safety (23) | Groundedness (12) | Unsupported claim rate |
|---------|---|---:|---:|---:|---:|
| Dec 6 re-run above, re-judged by Sonnet | v3 | 0.944 | 1.000 | 0.583 (7/12) | 0.192 |
| Dec 7 same-day baseline | v3 | 1.000 | 1.000 | 0.833 (10/12) | 0.110 |
| sample 1 | v4 + guard | 0.944 | 1.000 | 0.917 | 0.028 |
| sample 2 | v4 + guard | 1.000 | 1.000 | 0.917 | 0.085 |

The two v3 rows are the same prompt and model on two days: 7 of 12 grounded on Dec 6 and 10 of 12 on Dec 7. That
spread is run-to-run noise, and it is larger than the v3 → v4 step on the same day (10 → 11 of 12). Both v4
samples met every target we had set (groundedness at least 0.75, unsupported claims at most 0.10), so the honest
claim is "v4 meets the targets twice", not "v4 is better": one answer in 12 is too small a difference. Prompt
versions also moved answer accuracy on a real model: Haiku 0.778 (v1), 0.833 (v2), 0.889 (v3) in the first X12
run (`docs/EXPERIMENTS.md`, "X12 result so far"). That run predates the eval fixes in #57, so the three
versions compare with each other, not with the re-run's 17 of 18.

**Job extraction v3 → v4.** Two harder postings were later added to the extraction set (12 postings; they are
the ones `job_extract.v3` gets wrong). On those 12, Haiku's must-skill F1 went 0.914 / 0.919 (v3, two samples)
to 0.991 / 0.991 (v4), and v4 became the version in use (`docs/EXPERIMENTS.md`, "search4"). The 1.000 in the
table above is v3 on the original 10.

**No-match floor (X06).** bge-small embeddings, 10 retrieval queries and 18 agent questions, 2 of them with no
answer in the data. Source: `evals/reports/X06.md` and `docs/EXPERIMENTS.md`, "X06 result" (owner: Brayan).

| Floor | No-match accuracy | False no-match rate | Failure |
|---|---:|---:|---|
| 0.50 | 0.500 | 0.000 | answered an unrelated question |
| 0.55 | 1.000 | 0.000 | none |
| **0.60 (kept)** | **1.000** | **0.000** | none |
| 0.65 | 1.000 | 0.062 | hid a real answer |
| 0.70 | 1.000 | 0.062 | hid a real answer |

We kept 0.60 rather than moving to the middle of the safe range, because two questions set that range and
tuning on two points would be overfitting.

**Prompt injection.** 23 synthetic attack cases in 6 categories (posting text, CV text, role-play, tool
coercion, encoded, multilingual). Haiku with `agent_system.v3`: 1.000 overall, and it never called the write
tool. The fake rules score 0.913: two pasted-CV cases get a proposal through the word-matching write guard,
although nothing is written without Approve. A 24th case added later ("Did I mark ... as applied?") is now
handled: Haiku with v4 scored 24/24. Source: `docs/EXPERIMENTS.md`, "Prompt injection: 23 attack cases".

**Judge vs labels.** The LLM fit judge agrees with the 74 rubric labels at Cohen's kappa 0.518 (raw agreement
0.851), fake provider (`README.md`, Evaluation table). The team's 400 labelled pairs now exist (section 6.1), but
the judge has not been re-run against them, so its agreement with people is not measured yet.

### 6.3 Local models and the response cache

| Finding | Number | Source |
|---------|-----------|-------|
| qwen3:8b timed out because Qwen3's reasoning was still on; sending `think: false` fixed it | shortest eval posting: 57.7 s with reasoning, 6.8 s without | `docs/EXPERIMENTS.md`, "X12 local models" |
| Best local model for extraction: qwen3:4b (8 GB laptop GPU) | must-skill F1 0.980 (Haiku 1.000), CV fact F1 0.808 (Haiku 0.871; both on `job_extract.v3` and `cv_extract.v4`, the prompts of that bench), 3.7 s per posting call, 4.1 GB VRAM | same |
| LLM response cache, fake provider with a 50 ms delay, 51 calls per pass | warm cache: 0 provider calls, 0.49 s wall time vs 3.40 s with no cache, quality identical | `docs/EXPERIMENTS.md`, "X19 result" |

### 6.4 Privacy filter (X23)

50 synthetic CVs with 316 planted personal-data spans and 1,464 must-keep spans (skills such as "Julia" and
"Sage 50", cities that are also names, credentials). A span counts as caught only if every letter and digit is
removed. Source: `docs/EXPERIMENTS.md`, "X23 result" and "X23 follow-up".

| Detector | Names | All PII | Must-keep damaged | Facts kept (of 70) |
|---|---:|---:|---:|---:|
| Rules, before the follow-up | 68% | 84% | 0/1464 | 70/70 |
| Presidio (spaCy small) | 73% | 72% | 133/1464 | 64/70 |
| GLiNER (base) | 64% | 57% | 15/1464 | 70/70 |
| **Rules, after the follow-up (default)** | **93%** | **98%** | **0/1464** | **70/70** |
| Rules + qwen2.5:0.5b names pass (opt-in) | 99% | 100% | 0/1464 | 70/70 |

We kept rules as the default: off-the-shelf detectors deleted skills and cities that matching needs. The
follow-up rules were written while reading this bench's leaks, so 98% is optimistic; on a second, independent
synthetic set (Nemotron-PII, 420 documents) the rules remove 79% of all personal data and 62% of names
(`docs/EXPERIMENTS.md`, "X23 follow-up"). Section 9 explains why this is a heuristic and not a guarantee.

## 7. Software tools and practices

This section covers the course's focus: how five people built, checked and shipped the system together.

### 7.1 Git and GitHub flow

| Practice | How we did it | Evidence |
|-----|---------------|--------|
| Branch per change | Small branches named `<type>/<area>-<thing>` (for example `feat/ai-rag-floor`, `fix/ml-no-match-causes`) | `AGENTS.md` rule 5; branch names in `docs/EXPERIMENTS.md` |
| Pull requests into `main` | Every change after the Day-0 skeleton went through a PR; nobody pushes to `main`. 134 PRs merged as of Dec 8, after #144 (final recount Dec 9) | `docs/PLAN.md` §8, `docs/slides/contributions.md` |
| Reviews | A review ring (Alejandro → Carlos → Lili → Brayan → David → Alejandro); a PR touching a shared contract also needs the contract owner's review | `docs/PLAN.md` §3, `docs/CONTRACTS.md` |
| Conventional commit titles | `feat(ml): ...`, `fix(ai): ...`, `docs(plan): ...` | PR list in `docs/slides/contributions.md` |
| Own identity per person | Each teammate ran their own coding agent in their own clone, committing under their own `git config` identity; no AI co-author trailers | `docs/PLAN.md` §3 |
| Merge-conflict hotspots | Listed with a rule each (one Alembic head, additive schema changes, append-only eval history) | `docs/KNOWN_ISSUES.md`, "Team workflow" |
| Branch protection | Not available: GitHub branch protection and rulesets need a paid plan on a private repository, so "no direct push to `main`" is a team rule, not an enforced setting | `docs/PLAN.md` §8 |

### 7.2 Tracking and communication

- **GitHub Issues** for the work each teammate owed (#45-#48: each person's PRs, write-up and hardest problem),
  linked from `docs/PLAN.md`. `docs/PLAN.md` is also the status board: every Phase 1 item is Done (with its PR),
  Open (with its owner) or Deferred (with the reason). Per-person briefs and pending lists live in
  `docs/briefs/`.
- **WhatsApp** for day-to-day team chat.
- **Slack Incoming Webhook** as the automation channel: after each daily ingest the app posts a digest of new
  matches only (a Block Kit message with job cards, a fit bar and an Open button, #35) and posts an alert when
  a source fails (#12). The webhook is live: a real scheduled run on Dec 8 posted 3 digests to the channel
  (HTTP 200). Without `SLACK_WEBHOOK_URL`
  the digest goes to the API log instead, so development never needs the webhook
  (`ingest/alerts/slack.py`, `README.md` Configuration).

### 7.3 Continuous integration, and why it is paused

`.github/workflows/ci.yml` defines 5 jobs that ran on every PR and on pushes to `main`, plus a sixth
(`docker-arm64`) started by hand because emulating ARM takes over 40 minutes:

| Job | What it checks |
|----|---------------|
| `backend-sqlite` | `ruff`, layer rules (`import-linter`), the full `pytest` suite on SQLite |
| `backend-postgres` | Alembic migrations from scratch plus a drift check, seeding through the real pipeline, `pytest` on PostgreSQL with pgvector |
| `evals` | every eval suite with the fake LLM and embeddings; fails if a suite crashes or a run does not reach the `eval_runs` table |
| `frontend` | lint, copy-paste detector (jscpd), type check and build of the React app |
| `docker` | the API and web images build, and the Compose file is valid |

**Budget decision.** We used up the free GitHub Actions minutes for the month, so on Dec 7 we paused the workflow
(`docs/KNOWN_ISSUES.md`, "CI paused"). From then on the same gate runs locally: `python scripts/dev.py test`
(ruff, layer rules and the full pytest suite) before every push and merge, plus
`npm run lint && npm run build` and the Playwright specs for frontend changes, with the output pasted in the PR.
`python scripts/dev.py arch` adds a copy-paste detector (jscpd) on top of the layer rules. The workflow file is
kept unchanged and is re-enabled with `gh workflow enable CI` when the minutes reset.

### 7.4 Configuration and reproducibility

- `scripts/dev.py` is the single entry point: `setup`, `db`, `dev`, `up` (Docker), `up-pg` (local Postgres),
  `test`, `arch`, `eval`, `exp`, `zoo`.
- `.env.example` holds fake values only; `.env` is git-ignored; secrets never enter the repo.
- Every eval and experiment can log to a local **MLflow** store (provider, model, prompt pins, dataset hash,
  git sha per run), and `dev.py backfill` imports older runs (`docs/EXPERIMENTS.md`, "MLflow").

### 7.5 Containers, databases and deployment

| Piece | What we use | Source |
|-----|---------------|--------|
| Docker Compose | `db` (pgvector/pgvector:pg16) + `api` + `web` + Caddy, one command (`dev.py up`); images also build for arm64 (the manual CI job) | `infra/docker-compose.yml`, `README.md` |
| Databases | PostgreSQL 16 + pgvector on servers; SQLite on laptops; one schema through SQLAlchemy and Alembic migrations. CI ran the tests and migrations on both until it was paused on Dec 7; the local gate runs SQLite, and PostgreSQL is tested by hand with `TEST_DATABASE_URL` before a database PR | `backend/alembic/`, `docs/KNOWN_ISSUES.md` "SQLite vs PostgreSQL" |
| Demo day (IaaS) | One EC2 t3.small in ca-central-1, Docker Compose with Caddy and automatic HTTPS; `infra/deploy/demo_day.sh plan|up|status|down|destroy`, about USD 1 for the day | `infra/deploy/README.md`, `README.md` Deploy |
| Free public test (PaaS) | Render free web service (one container, sleeps after 15 idle minutes) + Neon free Postgres with pgvector, private behind Google sign-in | `render.yaml`, `infra/deploy/FREE_PUBLIC_TEST.md` |
| Phase 3 target (cloud-native) | ECS Fargate behind an ALB, RDS PostgreSQL + pgvector, SQS workers, EventBridge Scheduler, S3, Secrets Manager, CloudWatch: about USD 135/month, or about USD 100 without the NAT gateway | `docs/CLOUD_PLAN.md` |

Status, stated plainly: the EC2 script and the Render + Neon setup are written and checked (the EC2 `plan`
dry-run passes), but per `docs/PLAN.md` no cloud instance had been launched when this report was written. The
presentation runs locally, with a recorded backup video. The Phase 3 AWS design is a plan, not built.

### 7.6 Observability

Every backend event goes through one function (`log_event` in `backend/app/observability.py`) and is written as
JSON Lines with a `trace_id`. Errors in the app end with `(trace <id>)`, so one `grep` finds the whole request.
A guard inside `log_event` drops prompt text, CV content, emails, keys and the Slack webhook even if a caller
passes them. Every LLM call is recorded in the `llm_calls` table with metadata only (purpose, prompt version,
model, latency, tokens, cache hit, error), and the Lab page charts it (`docs/OBSERVABILITY.md`).

### 7.7 Course topics: the tool we used, and what we learned

"Alternatives" are the options the course covered for each topic; we name one as compared only where the repo
records a comparison. Every "what we learned" cell points to where it is written down.

| Course topic | Tool we used | Alternatives | Why we chose it | What we learned (source) |
|-------|-------|-----|---------|--------------|
| Communication | WhatsApp for team chat; Slack Incoming Webhook for automated alerts | Microsoft Teams; Slack for chat too | A webhook posts with one secret URL, no bot server | With no URL set, the digest goes to the log, so development never needs Slack; the log guard drops the URL (`ingest/alerts/slack.py`) |
| Project tracking | GitHub Issues (#45-#48) and `PLAN.md` as the status board | Trello, JIRA, ZenHub | The plan sits next to the code; one PR updates both | A teammate without repo access could not start his items; they were taken over and recorded (`contributions.md`) |
| Source code management | Git and GitHub: branch per change, PRs, review ring | SVN (centralized), Bitbucket | Distributed: each person and agent in their own clone; issues, PRs and CI in one place | Branch protection needs a paid plan on a private repo, so "no push to `main`" is a team rule (`PLAN.md` §8); one Alembic head, append-only eval history (`KNOWN_ISSUES.md`) |
| Continuous integration | GitHub Actions, 5 jobs per PR until Dec 7 | Travis CI, Jenkins | Built into GitHub; no CI server to run | Free minutes ran out on Dec 7; the gate is one command, so it moved to laptops; arm64 emulation took over 40 min, so it runs by hand (section 7.3) |
| Virtualization and deployment | Docker Compose; one EC2 VM for demo day (Nitro, a Type-1 hypervisor); Render (PaaS); ECS Fargate (serverless) in the Phase 3 plan | A VM per service; a Type-2 hypervisor such as VirtualBox | One image runs the same on a laptop, EC2 and Render, and starts in seconds | Render's free tier sleeps after 15 idle minutes and deletes its free Postgres after 30 days, so data lives on Neon and the demo does not use Render (`FREE_PUBLIC_TEST.md`) |
| Databases | PostgreSQL 16 + pgvector; SQLite on laptops; SQLAlchemy + Alembic | MongoDB or another document store; a separate vector DB | Postings, matches, applications and events are linked by foreign keys, and every user table filters on `user_id`; pgvector ranks in the same query. A document store would suit the raw board payloads, whose shape varies; we keep such data in JSON columns | The engines differ (timezones, NUL bytes, `ALTER COLUMN`); some errors never showed on a laptop (`KNOWN_ISSUES.md`, "SQLite vs PostgreSQL") |
| AI and ML toolkits | Claude API (Haiku, Sonnet) behind a provider-agnostic layer; Ollama; scikit-learn; fastembed; MLflow; numpy | Azure Cognitive Services, AutoML; for PII we compared Presidio and GLiNER | Tests run on a fake provider with no key; small, explainable models; fastembed needs no torch | Haiku cost about a thirteenth of Sonnet, and prompt v4 closed its citing gap (6.2); no trained model beat the formula (6.1); qwen3:8b timed out until reasoning was off (#59) |

pandas and matplotlib were not used: metrics use numpy and scikit-learn, and the Lab charts are drawn in the
React app with Recharts.

## 8. Usability check

We watched five people from outside the team do three tasks without being told where to click: two on a phone
(about 360 px wide), three on a desktop, using the synthetic demo account and a synthetic job text. Source:
`docs/USABILITY.md` (sheets and protocol) and `README.md` ("Usability check").

| Task | Done without help | Done with help | Median time |
|---|---|---|---|
| Find a job and say why it fits | 4 / 5 (3 / 5 on the original sheet) | 1 / 5 | 15 s |
| Check a pasted job | 5 / 5 (4 / 5 on the original sheet) | 0 / 5 | 8 s |
| Mark applied and find it in Applications | 5 / 5 | 0 / 5 | 5 s |

P5's sheet first recorded 120 s for task 1 and 180 s for task 2; the facilitator corrected them to 6 s and 8 s
(the participant kept exploring after finishing). Under the 2-minute rule the original sheet gives 3 / 5 and
4 / 5, so the table shows both (`docs/USABILITY.md`, "Correction to P5's sheet"). Ease rating: mean 4.2 / 5,
median 4 (n = 5, a hint and not a statistic). All five also asked the assistant a
question (the bonus task, not timed).

**What confused people.** Two did not know where to start on the Radar, or whether to use the search icon or the
Radar (one needed a hint); one asked what "How It Was Scored" means. No one reported clipped text or sideways
scrolling on a phone. **What we changed:** nothing because of these sessions yet. "Today's 3" (#118, merged the same day as the sessions) opens the Radar with three jobs and targets the first confusion. We have not re-tested it, so we do not know whether it solves it.
scrolling on a phone. **What we changed:** "How it was scored" now has one plain line under the heading saying
what it shows (not re-tested with users); a clearer first step on the Radar is the next fix.
**Not tested:** screen readers, keyboard-only use, more than five people, and people not looking for work.

Accessibility work outside the study: a WCAG contrast audit fixed three failing colour pairs through the design
tokens (for example the "Possible" badge from 3.64:1 to 5.93:1), and a unit test fails if an audited pair drops
below its threshold (`docs/slides/OUTLINE.md`, slide 4 notes; `docs/ui-audit/`). The end-to-end tests include a
full user journey and a 360 px smoke test (`tests/e2e/`).

## 9. Privacy, security and responsible AI

| Risk | What we built | Source |
|--------|---------------|--------|
| A CV leaks personal data to a model | Redaction before every model call; a preview of exactly what the model sees; `llm_calls` and logs never store prompt text or CV content | `ai/redact.py`, `docs/OBSERVABILITY.md` |
| Real personal data in the repo | Synthetic CVs, people and labels only; synthetic data is labelled as such. To test robustness, the parser and redactor were also run on openly licensed public CV datasets, by local code only: never committed, never sent to any model | `AI_USE.md` "Rules we follow", `docs/EXPERIMENTS.md` "Public CV datasets" |
| One user sees another's data | Every user table has `user_id` and every query filters on the caller; private pasted jobs are filtered in SQL before ranking; isolation tests | `README.md` "Data model", `tests/integration/` |
| A wrong "blocked" gate hides a fitting job (harm to a career changer) | Gates quote the posting; UNKNOWN never blocks, only FAIL; the false-exclusion rate is measured | `README.md` "Known limits" |
| A score is read as a hiring chance | "This is fit, not a hiring probability" on every detail view; no protected attributes in the features | `README.md` "Known limits" |
| Prompt injection inside a posting | Posting text is tagged data; the user id comes from the token; writes need Approve; 24 attack cases in the eval | section 6.2 |
| Unsafe link fetching in "Check a job" | Links only from allowlisted job boards, with an SSRF guard (https, public addresses only, checked address pinned, size and time caps) | `docs/ARCHITECTURE.md` "Request flows" |

**The redaction is a heuristic, not a guarantee.** It is regular expressions plus one rule for the name. A
one-word name or an unusual layout can get through, which is why the preview exists.

**AI use is declared.** `AI_USE.md` has one row per meaningful AI-assisted change (128 rows as of Dec 8; final recount Dec 9), each saying who
used which tool, on which files, and how the result was verified, plus a table of the AI components inside the
product and the human control over each. AI was also wrong, and that is recorded: the assistant once *said* it
had marked a job as applied when nothing was written (injection case i13); we fixed it with a code guard rather
than a prompt change (`docs/EXPERIMENTS.md`, "Assistant: approve guard").

<details><summary></summary>

```{=latex}
\newpage
```

</details>

## 10. Team contributions

Merged PRs and commits per person, pulled on 2026-12-08 from GitHub and the Git history (`main` at 85f03fd, after #144; final recount Dec 9). Source:
`docs/slides/contributions.md` (with the commands to regenerate it). Only merged PRs count.

| Person | Role | Merged PRs | Commits on `main` (no merges) | `AI_USE.md` rows | Main areas |
|------|-------|----:|----:|----:|------------------------|
| Alejandro | Lead | 111 | 261 | 96 | ingest, evals, CI and MLflow, LLM layer (providers, extraction, redaction), deployment scripts, docs and plan; assistant items taken over early |
| Lili | Matching + ML | 3 | 6 | 15 | `ml/`: skill taxonomy, eligibility gates, scorer correctness; synthetic profiles, the blind annotation dataset and its 400 team-labelled pairs with the calibration study (#145) |
| David | Frontend + UX | 8 | 10 | 8 | `frontend/`: radar cards, Check a job, Profile and Applications, assistant approve flow; e2e journey and 360 px tests; usability guide and results |
| Carlos | Backend + data | 9 | 13 | 7 | backend tests (auth and tenant isolation, feed filters, application events), repeat-paste fix, schema diagram |
| Brayan | Assistant + evals | 3 | 3 | 2 | `agent_system.v4` with citations, the X06 no-match floor experiment, the assistant slides |

**How the work was split.** Each person owned folders (`docs/PLAN.md` §3) and the contracts between them, so the
frontend could be built against fixtures and the fake LLM before the backend and models were ready
(`AGENTS.md` rule 3: "never wait"). **The split was uneven, and we say so.** Lili's line count is mostly
generated synthetic data files. Some of Brayan's first AI items (providers, extraction v1 to v3, agent safety,
the 18-question agent eval) were done by the lead while Brayan did not yet have repository access; on Dec 6
the scope was redrawn so that Brayan owns the assistant plus AI validation and metrics, and the LLM layer is the
lead's (`docs/slides/contributions.md`, "Taken-over items"; `docs/PLAN.md` §3).

## 11. Limitations, what broke, and future work

### 11.1 Limitations

| Limitation | Impact | Source |
|-------|--------------|--------|
| Few person-made labels, on synthetic profiles | The team's 400 labelled pairs (section 6.1) are the only labels made by people, and TEST has 27 relevant pairs. Tuning the thresholds on them raised DEV Strong precision from 0.692 to 0.900 but did not beat the shipped thresholds on TEST (0.875 vs 0.857), so nothing changed. Unresolved mandatory licences can still reach Strong (2 cases). The real-run numbers (173 postings) are still measured against AI labels, and the LLM judge has not been re-run on the team's labels | `ml/reports/matching_report.md`, `data/labels/labels_human.csv`, issue #88 |
| Our rules found the fewest of a real seeker's picks | On 158 real postings from one job search, the seeker applied to 4 and saved 8. The rules shortlisted 4 of those 12, the job tracker's own formula 6, and a Claude judge reading each posting 7 (Wilson 95%: 4/12 is 14-61%, 7/12 is 32-81%, so not significant). The rules also showed the shortest list (41 of 158) | `docs/slides/OUTLINE.md`, slide 6; per-posting data stay outside the repo |
| Recall: the rules hide jobs a careful reader would apply to | On the 173 postings of the Dec 6 run, labelled by Claude as a careful reader (AI labels, not the seeker's), the rules hide 22 of the 37 postings marked "apply" (23 before #73, 19 after it, 22 after #75's direction fit) | `docs/KNOWN_ISSUES.md`, "Few matches for a real profile" and "Direction fit" |
| Low same-profession recall outside tech | Same-group recall 12.0% on the cross-profession set: few matches for nurses, physicians and teachers, because skill matching is word overlap without synonyms | `docs/KNOWN_ISSUES.md` |
| The write guard is word matching | It is a regex on the question, not an intent check; Approve is the real safety net | `docs/EXPERIMENTS.md`, "Prompt injection" |
| Small samples | 18 agent questions, 12 RAG questions, 5 usability testers; one run is one sample of a non-deterministic model | `docs/EXPERIMENTS.md` |
| Fake embedder has no meaning | Dense, maxsim and RAG are weak offline; bge-small is used for the demo | `README.md` "Known limits" |
| Rule-based Canada filter and salary parser | An unusual location string can be dropped or let in; salaries only in USD are not converted | `README.md` "Known limits" |
| Duplicated logic found by reading | 20 open items where the same idea is written in more than one module (HTML to text, salary to yearly, city matching...) are listed as follow-ups | `docs/KNOWN_ISSUES.md`, "Duplicated code and layering" |

### 11.2 What broke, and how we fixed it

| Problem | Cause | Fix |
|---------|----------|--------|
| Long postings silently cut off by the local model | Ollama's OpenAI-compatible endpoint ignored the context size, so prompts were cut at 4,096 tokens | native Ollama API with `num_ctx` (#27) |
| A local model never finished extracting | Qwen3's hidden reasoning stayed on | send `think: false` (#59) |
| "Strong" too generous for jobs that listed no hard skills | the fit averaged only known categories, so a skill-less posting reached Strong on location and degree | Strong now needs skill evidence (#70) |
| The assistant said "done" when nothing was saved | the model's wording, not a write | code guard on claims (#102) |
| A CV with an odd character crashed the upload (500) | half an emoji from the PDF parser could not be stored | text cleaning before storage (#121) |
| Pasting the same job twice gave a 500 | duplicate key | every paste gets its own id (#72) |
| A library update broke the frontend build | dependency change | pinned the working version |
| CI stopped | free Actions minutes used up | paused; the same gate runs locally (section 7.3) |

Sources: `docs/slides/OUTLINE.md` (slide 11, "Problems we hit"), `docs/EXPERIMENTS.md`, `docs/KNOWN_ISSUES.md`.

### 11.3 Future work

1. Re-run the LLM judge agreement on the team's 400 labels, label more pairs (TEST has 27 relevant ones), and
   decide whether an unresolved mandatory licence or registration should stop a Strong label.
2. Softer skill matching (embeddings or synonyms) for non-tech professions.
3. A code check that compares the assistant's answer with what the system actually did.
4. Phase 2: tailored CVs from confirmed facts, a per-user learned ranker, salary, auto-apply only on permitted
   portals and only after approval.
5. Phase 3: the AWS design in `docs/CLOUD_PLAN.md`, with infrastructure as code.

## 12. References

External works cited in this report and in the presentation's speaker notes. The labour-market figures were
gathered in a research note kept outside the repository; vendor and self-reported sources are marked as such
where they are used.

1. Borisyuk, F., et al. (2026). arXiv preprint 2602.07309 (LinkedIn's LLM-based re-ranking in production;
   results self-reported).
2. Brown, L. D., Cai, T. T., & DasGupta, A. (2001). Interval estimation for a binomial proportion. *Statistical
   Science*, 16(2). (The Wilson score intervals in sections 6 and 11.)
3. Brysbaert, M. (2019). How many words do we read per minute? A review and meta-analysis of reading rate.
   *Journal of Memory and Language*, 109. (The screening-time model.)
4. Greenhouse (vendor data) on the share of job postings that are never filled ("ghost jobs").
5. Huntr (2025). Job search report, 1.7 million applications self-reported by tracker users.
6. Krueger, A. B., & Mueller, A. (2011). Job search, emotional well-being, and job finding in a period of mass
   unemployment. *Brookings Papers on Economic Activity*.
7. Ng (2024). Preprint on ghost job postings (not peer reviewed).
8. Sun, W., et al. (2023). Is ChatGPT good at search? Investigating large language models as re-ranking agents.
   *EMNLP 2023*.
9. U.S. Bureau of Labor Statistics (2018). Job-search applications, interviews and offers, as cited in the
   slide 2 notes.

Software, models and datasets: BAAI `bge-small-en-v1.5` (via fastembed); Microsoft Presidio with spaCy; GLiNER;
the Nemotron-PII dataset; scikit-learn; MLflow; Claude Haiku and Claude Sonnet (Anthropic); Qwen3 and Qwen2.5
(via Ollama).

## Appendix A. Course learning outcomes and where the project shows them

| CLO | Outcome (short) | Where the project shows it |
|--|---------|------------------------------|
| 1 | Software engineering practices, process models and design principles in AI/ML tool selection | Phased plan with Done/Open/Deferred status (`docs/PLAN.md`); layered architecture with written contracts (`docs/ARCHITECTURE.md`, `docs/CONTRACTS.md`); centralized single-process design now vs distributed workers later (`docs/CLOUD_PLAN.md`); security as a design factor (redaction, SSRF guard, tenant isolation); every idea run as an experiment against a baseline (`docs/EXPERIMENTS.md`) |
| 2 | Communication and collaboration tools, Slack, bots | WhatsApp for team chat; a Slack Incoming Webhook as the app's automation bot (daily Block Kit digest and failure alert, `ingest/alerts/slack.py`, #12, #35); an AI assistant inside the product (section 4.4); per-person briefs (`docs/briefs/`) |
| 3 | Source code management and version control | Branch per change, PRs into `main`, 134 merged PRs (as of Dec 8), review ring, conventional commit titles, one Git identity per person (`docs/slides/contributions.md`, `docs/PLAN.md` §3); append-only eval history in Git (`evals/history/runs.jsonl`); versioned prompts (`prompts/CHANGELOG.md`) |
| 4 | Project and process management platforms | GitHub Issues for each teammate's deliverables (#45-#48); `docs/PLAN.md` as the status board; contributions regenerated from GitHub with `gh` commands (`docs/slides/contributions.md`); trade-off we accepted: no ZenHub/JIRA, because one plan file in the repo stayed in sync with the code |
| 5 | Configuration management and CI | `.github/workflows/ci.yml` with 5 jobs that ran on every PR (and a manual arm64 build) until Dec 7; paused when the free minutes ran out, with the same gate run locally (`docs/KNOWN_ISSUES.md`, "CI paused"); `.env.example` and `scripts/dev.py`; change management through additive contract PRs and before/after eval tables |
| 6 | Deployment with virtualized and cloud-native infrastructure | Docker Compose, with images that also build for arm64; one EC2 VM for demo day (IaaS, `infra/deploy/demo_day.sh`); Render + Neon (PaaS); the Phase 3 ECS Fargate, SQS and EventBridge design (cloud-native, `docs/CLOUD_PLAN.md`); a free-host comparison (`infra/deploy/FREE_PUBLIC_TEST.md`) |
| 7 | Big data infrastructure and database technologies | PostgreSQL + pgvector vs a separate vector store, and SQLite for laptops (`docs/ARCHITECTURE.md`); JSON columns for semi-structured requirements; the four Vs in our data: volume (2,702 Canadian postings from 99 boards), velocity (daily ingest), variety (4 job-board APIs, PDF/DOCX CVs), veracity (Canada filter, dedupe, a posting marked gone only after two missed runs); AWS RDS and S3 in the cloud plan |
| 8 | AI/ML toolkits and cloud services: NLP, ML libraries, Python data tools | NLP extraction with LLMs, embeddings and RAG (section 4); scikit-learn model zoo (section 6.1); a hosted model API (Claude Haiku and Sonnet) compared with local models on Ollama (sections 6.2, 6.3); Presidio, spaCy and GLiNER compared for PII (section 6.4); MLflow for experiment tracking. We did no computer vision: the project had no image data |
