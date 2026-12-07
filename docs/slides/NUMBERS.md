# Where every number on the slides comes from

Every number and every example on a slide, and the source it was taken from. Two kinds of data appear in
the deck:

- **The real run.** 173 public job postings from one real job search, extracted with Claude Haiku and scored on
  2026-12-06. The run database and the person's application tracker are kept outside the repo; only aggregate
  counts and public posting titles reach the slides. No CV text is read or shown.
- **The synthetic demo.** Ana, the demo user, and the demo catalog are our synthetic fixtures (`data/fixtures/`),
  as AGENTS.md requires for any CV. The numbers shown for them are real outputs of our code on those fixtures,
  never typed by hand.

"Scored Dec 6" matters: the deadline gate depends on the date, so blocked counts drift day to day (26 on an
earlier scoring, 28 on Dec 6).

## Slide 1 (funnel and hook) and slide 2 (the problem)

| Number | Slide | Source | Date |
|---|---|---|---|
| 173 postings (175 fetched, 2 duplicates) | 1, 2 | the real run database | Dec 6 |
| 3 Strong / 34 Possible / 136 Not shown | 1, 2, 10 | rescore of the run with `ml/score.py score_many` at main 8fea8b8 (PR #70 merged) | Dec 6 |
| 37 worth a look (3 + 34) | 1 hook | same | Dec 6 |
| 28 blocked: language 15, deadline 10, degree 3, experience 2 (overlapping) | 1, notes | same, FAIL gates counted per posting | Dec 6 |
| 108 weak | 1 | same, non-FAIL postings labelled weak | Dec 6 |
| Before #70: 8 Strong / 25 Possible / 140 Not | 1 notes | same run rescored with the pre-#70 code | Dec 6 |
| "Of the 3 Strong, 2 pass every check; 1 waits on your answer" | 1 | eligibility of the 3 Strong: PASS, PASS, UNKNOWN (education) | Dec 6 |
| The five funnel cards and the eight slide 2 rows | 1, 2 | real posting titles and their real gate or skill reason from the same rescore; four titles shortened to fit | Dec 6 |
| About 6 h by hand for 173 (4.1 to 7.8 h) | 2 | reading-time model over the same 173 postings: skim at ~550 wpm to the dealbreaker plus ~15 s per page, keepers read fully at 238 wpm (Brysbaert 2019) | Dec 6 |
| About 13 min reading the 3 Strong | 2 | 3 × 4.3 min (the model's minutes per kept posting) | Dec 6 |
| ~6 s a job, scored in under 1 s | 2 | the 462-posting overnight run: 49 min wall time, USD 0.54 (Claude Haiku); scoring timed on the 173 | Dec 6 |
| Search effort falls by about a third in 12 weeks | 2 notes | Krueger & Mueller 2011 (Brookings), 6,025 people | published |
| 14 applications, 2 interviews in two months; offers 20% at 81+ applications vs 31% at 21–80 | 2 notes | US BLS 2018 | published |

## Slide 3 (daily pipeline), slide 4 (CV to facts), slide 6 (gates), slide 8 (assistant)

All four use Ana and the demo catalog, so the numbers are our code's real output on synthetic data.

| Number or example | Slide | Source |
|---|---|---|
| 15 job boards: Greenhouse 14, Lever 1 | 3 | `ingest/sources.yaml` |
| JSON: must_skills sql, excel, python; 2 years; bachelor | 3 | fixture fx-023, Insurance Data Analyst, Bluewater Assurance (`data/fixtures/postings.jsonl`) |
| Fit 86: skills 37/40, experience 14/15, location 15, education 10, domain 0/10, preferences 10/10 | 3, 6 | `WeightedScorer.breakdown` for Ana on fx-023 (demo template database, main 8fea8b8) |
| Feed: Data Analyst · Rideau Health 100, Insurance Data Analyst · Bluewater 86, Financial Analyst · Ottawa Transit 78 (Possible) | 3 | Ana's real top results on the demo catalog (`score_many`) |
| CV lines and fact chips (SQL 3, Python 2, Power BI 3, 4 years, bachelor, permanent resident; years of R null) | 4 | `data/fixtures/cv_ana.txt` and its ground truth `data/fixtures/facts.jsonl` |
| 9 gates; Bluewater 9 of 9 PASS; "Data Analyst, Project Delivery" UNKNOWN on PMP (fit 93); "Business Intelligence Analyst", Harbourline Retail, FAIL on location (Toronto) | 6 | `ml/gates.py evaluate_gates` for Ana on the demo catalog; two titles shortened |
| search_jobs picked; source 1 "Data Analyst · Rideau Health", quote "You have 3 of 3 must-have skills: excel, power bi, sql" | 8 | real `/v1/agent/ask` reply for "Which jobs match me in Ottawa?" on the deck demo server (fake LLM provider); the slide shows the first of its 5 sources |
| 5 tools, at most 4 calls | 8 | `ai/tools.py`, `ai/agent.py` MAX_AGENT_STEPS |
| The injected sentence | 8 | shortened from injection-eval fixture inj-001 (`data/fixtures/injection_postings.jsonl`) |

## Slide 7 (agreement)

| Number | Source | Date |
|---|---|---|
| 158 postings the tracker formula scored; calibrated mix over them 3 Strong / 31 Possible / 124 Not (78% Not) | the rescore joined to the person's application tracker, aggregates only | Dec 6 |
| Applied 4: 1 Possible, 3 Not; saved-only 8 | same | Dec 6 |
| 14 degree-only postings; AutoCV keeps 13 out (4 by gate, 9 by score) | same | Dec 6 |
| "AI-written reader labels: Strong right 2 of 3 (was 3 of 8)" | AI-written reader labels (Claude reading all 173 postings blind to AutoCV): `labels_claude/README.md` and `compare.json`, kept outside the repo with the run | Dec 6 |
| Accuracy about 0.37 and macro-F1 about 0.27 on both rules (notes only) | same `compare.json` (main 0.364 / 0.27; calibrated 0.37 / 0.273) | Dec 6 |
| 23 of the 37 "apply" postings hidden (25 before #70) (notes, slide 12) | same | Dec 6 |
| Arm 3: of 15 jobs AutoCV returned, the reader would apply to 12 (5 yes, 7 possible); 2 of the 3 "no" are outside the field | `labels_arm3.csv` with the same labels, reasons read for the 2 | Dec 6 |

## Slide 9 (AI results)

Numbers supplied by the evals run on Dec 6 and recorded in `docs/EXPERIMENTS.md` (Haiku vs Sonnet,
cross-judged): right tool 100% / 100% (18 questions); right answer 94% / 100%; injection 23 of 23 each; CV
facts F1 0.89 / 0.87 (5 CVs, cv_extract v5); p95 9.7 s / 8.6 s; grounded 58% / 83% and claims backed 81% / 93%
(12 answers); about 13x cheaper: USD 0.07 vs 0.91 for the same suites (`docs/EXPERIMENTS.md`, "Cost").

## Slide 10 (under the hood)

| Number | Source |
|---|---|
| 27 routes under /v1 | the running API's `/openapi.json` at main 8fea8b8: 27 operations under /v1, plus /health |
| Slack mock: "Dec 6 run: 3 Strong · 34 Possible"; AI Intern, Supply Chain · Toronto (Strong); Sr. Full Stack Engineer · Toronto (Possible, work permit?) | the Dec 6 rescore above; the first card is a Strong posting, the second a Possible one with an UNKNOWN work-permit gate |
| Demo day about USD 0.92 | `infra/deploy/README.md` cost table |
| LLM, Haiku, 173 postings, about USD 0.21 | the run's token counts, 742,840 input and 262,964 output, at list price USD 0.10 / 0.50 per million |
| Phase 3 about USD 100–135 a month | `README.md` cost table and `docs/CLOUD_PLAN.md` |
| qwen3:4b about 8 s a job | PR #59 (thinking off) |

## Slide 11 (what broke)

| Number | Source |
|---|---|
| Prompts cut at 4,096 tokens; native API with 8k context | PR #27 |
| Spearman 0.222 with the tracker, caught and shipped | PR #30; `docs/EXPERIMENTS.md` (first measurement, 158 joined postings) |
| Thinking off: about 8 s a posting | PR #59 |

## Slide 12 (hardest problem)

| Number | Source |
|---|---|
| Six inputs and their weights 40 / 15 / 15 / 10 / 10 / 10 | `ml/scorers.py` WEIGHTS |
| nDCG 0.905 (our formula) vs 0.903 (random forest) | `docs/EXPERIMENTS.md` model zoo table, Dec 6 |
| Only 64 rubric-generated pairs, unbalanced (5 strong, 10 possible, 49 not) | `docs/EXPERIMENTS.md`, same run |
| Recall: 23 of 37 "apply" jobs hidden | the AI-written reader labels above; causes: thin profile (13 skills) and "any of" skill lists extracted as "all of" |

## Removed or replaced in this pass

- **Slide 2:** the invented board ("50 results") and its made-up jobs became real postings from the 173 with
  their real reasons. The made-up hour figures became the reading-time model.
- **Slide 1:** the counts moved to the calibrated rule (#70), and the made-up cards became real postings.
- **Slide 3:** the invented "Northwind" job with a hand-built 84 became fixture fx-023 with its real 86
  breakdown. The invented feed (Northwind, Maple Labs, Bluefin) became Ana's real top three.
- **Slide 4:** the CV said 3 years and left the work permit unknown, but the fixture CV says 4 years and
  permanent resident. The slide now follows the fixture, and its real null is the years of R.
- **Slide 6:** the invented Northwind, Bluewater "Data Analyst II" and Rideau Health "Senior ML Engineer" jobs
  became three demo-catalog postings with their real gate results.
- **Slide 8:** the invented Northwind answer became the real /v1/agent/ask source and quote.
- **Slide 10:** the made-up Slack items and "2 new matches since yesterday" became the Dec 6 run. "25 routes"
  was stale and is now 27.
- **Slide 12:** "Strong is too generous: recalibrating" is done (#70) and was replaced by the recall problem.
- **Slide 7:** the old "3 of 8 Strong right" wording now cites the AI-written reader labels.
