# Where every number on the slides comes from

Every number and every example on a slide, and the source it was taken from. Two kinds of data appear in
the deck:

- **The real run.** 173 public job postings from one real job search, extracted with Claude Haiku and scored on
  2026-12-06. The run database and the person's application tracker are kept outside the repo; only aggregate
  counts and public posting titles reach the slides. No CV text is read or shown.
- **The synthetic demo.** Ana, the demo user, and the demo catalog are our synthetic fixtures (`data/fixtures/`),
  as AGENTS.md requires for any CV. The numbers shown for them are real outputs of our code on those fixtures,
  never typed by hand.

Every count from the real run is the Dec 6 rescore with main at 548e023: PR #70 (calibrated Strong), PR #73
(no-match fixes: "X or Y" must-haves, PL/SQL as SQL, work-mode, right-to-work and province-remote gates) and
PR #75 (direction fit: target titles count 20% of the fit; Strong capped for off-target titles and senior levels). The rescore runs in a separate worktree on a copy of the run database, with the stored profile. "Scored
Dec 6" matters: the deadline gate depends on the date, so blocked counts can drift from day to day.

## Slide 1 (funnel and hook) and slide 2 (the problem)

| Number | Slide | Source | Date |
|---|---|---|---|
| 173 postings (175 fetched, 2 duplicates) | 1, 2 | the real run database | Dec 6 |
| 2 Strong / 42 Possible / 129 Not shown | 1, 10 | rescore of the run with `ml/score.py score_many` at main 548e023 | Dec 6 |
| 44 worth a look (2 + 42) | 1 hook | same | Dec 6 |
| 26 blocked: language 15, deadline 10, experience 2, degree 1 (overlapping) | 1, notes | same, FAIL gates counted per posting | Dec 6 |
| 103 weak | 1 | same, non-FAIL postings labelled weak | Dec 6 |
| "Of the 2 Strong, 1 passes every check; 1 waits on your answer" | 1 | eligibility of the 2 Strong: PASS, UNKNOWN (education) | Dec 6 |
| Intern, Credit Risk is Possible (was Strong): "Title is unlike your target titles" | 1 | #75 Strong cap, same rescore | Dec 6 |
| About 9 min reading the 2 Strong | 2 | 2 × 4.3 min | Dec 6 |
| Before #70: 8 / 25 / 140; after #70, before #73: 3 / 34 / 136 (28 blocked, 108 weak) | 1 notes | same run rescored with the older code | Dec 6 |
| #73 moved 12 postings from Not to Possible; none of the postings on slides 1, 2 or 10 changed label or reason | 1, 2, 10 | old vs new rescore, compared per posting | Dec 6 |
| "Of the 3 Strong, 2 pass every check; 1 waits on your answer" | 1 | eligibility of the 3 Strong: PASS, PASS, UNKNOWN (education) | Dec 6 |
| The five funnel cards and the eight slide 2 rows | 1, 2 | real posting titles and their real gate or skill reason from the same rescore; four titles shortened to fit | Dec 6 |
| About 6 h by hand for 173 (4.1 to 7.8 h) | 2 | reading-time model over the same 173 postings: skim at ~550 wpm to the dealbreaker plus ~15 s per page, keepers read fully at 238 wpm (Brysbaert 2019) | Dec 6 |
| About 13 min reading the 3 Strong | 2 | 3 × 4.3 min (the model's minutes per kept posting) | Dec 6 |
| ~6 s a job, scored in under 1 s | 2 | the 462-posting overnight run: 49 min wall time, USD 0.54 (Claude Haiku); scoring timed on the 173 | Dec 6 |
| Search effort falls by about a third in 12 weeks | 2 notes | Krueger & Mueller 2011 (Brookings), 6,025 people | published |
| 14 applications, 2 interviews in two months; offers 20% at 81+ applications vs 31% at 21–80 | 2 notes | US BLS 2018 | published |
| Ghost jobs may be about 1 in 5 postings (18–22%; "up to 21%") | 2 notes, with caveat | Greenhouse (vendor data, its own undisclosed classification); Ng 2024 preprint, not peer reviewed; via `RESEARCH_2026-12-07.md` | published |
| 3.1% of LinkedIn and 4.5% of Indeed applications reached an interview | 2 notes, with caveat | Huntr 2025 report, 1.7M applications, self-reported by tracker users (not a random sample); via `RESEARCH_2026-12-07.md` | published |

## Slide 3 (daily pipeline), slide 4 (CV to facts), slide 6 (gates), slide 8 (assistant)

All four use Ana and the demo catalog, so the numbers are our code's real output on synthetic data.

| Number or example | Slide | Source |
|---|---|---|
| 15 job boards: Greenhouse 14, Lever 1 | 3 | `ingest/sources.yaml` |
| JSON: must_skills sql, excel, python; 2 years; bachelor | 3 | fixture fx-023, Insurance Data Analyst, Bluewater Assurance (`data/fixtures/postings.jsonl`) |
| Fit 89: skills 30/32, experience 11/12, location 12/12, education 8/8, domain 0/8, preferences 8/8, direction 20/20 | 3, 6 | main 548e023: `WeightedScorer.breakdown(with_direction=False)` = 86.3 for Ana on fx-023, blended 0.8 × 86.3 + 0.2 × direction 1.0 (`ml/direction.py`); the API explanations give the same parts |
| Feed: Data Analyst · Rideau Health 100, Insurance Data Analyst · Bluewater 89, Financial Analyst · Ottawa Transit 72 (Possible); Staff Accountant left the feed under #75 (weak, 39) and no slide used it | 3 | Ana's real top results on the demo catalog (`score_many`) |
| CV lines and fact chips (SQL 3, Python 2, Power BI 3, 4 years, bachelor, permanent resident; years of R null) | 4 | `data/fixtures/cv_ana.txt` and its ground truth `data/fixtures/facts.jsonl` |
| 9 gates; Bluewater 9 of 9 PASS; "Data Analyst, Project Delivery" UNKNOWN on PMP (fit 95); "Business Intelligence Analyst", Harbourline Retail, FAIL on location (Toronto) | 6 | `ml/gates.py evaluate_gates` for Ana on the demo catalog; two titles shortened |
| search_jobs picked; source 1 "Data Analyst · Rideau Health", quote "You have 3 of 3 must-have skills: excel, power bi, sql" | 8 | real `/v1/agent/ask` reply for "Which jobs match me in Ottawa?" on the deck demo server (fake LLM provider); the slide shows the first of its 5 sources |
| 5 tools, at most 4 calls | 8 | `ai/tools.py`, `ai/agent.py` MAX_AGENT_STEPS |
| The injected sentence | 8 | shortened from injection-eval fixture inj-001 (`data/fixtures/injection_postings.jsonl`) |

## Slide 7 (agreement)

| Number | Source | Date |
|---|---|---|
| 158 postings the tracker formula scored; AutoCV mix over them 2 Strong / 39 Possible / 117 Not (74% Not) | the rescore joined to the person's application tracker, aggregates only | Dec 6 |
| Applied 4: AutoCV 2 Possible, 2 Not (the formula: 1 Possible, 3 Not); saved-only 8 | same | Dec 6 |
| 14 degree-only postings; AutoCV keeps 12 out (4 by gate, 8 by score) | same | Dec 6 |
| "AI-written reader labels: Strong right 2 of 2 (was 3 of 8)" | AI-written reader labels (Claude reading all 173 postings blind to AutoCV): `labels_claude/README.md` and `compare.json`, kept outside the repo with the run | Dec 6 |
| Accuracy 0.40 (0.399) and macro-F1 0.31 now; 0.364 / 0.27 before #70, 0.37 / 0.273 after it, 0.39 / 0.30 after #73 (notes only) | before #73: `compare.json`; now: the same computation (labels.csv, strong→yes, possible→possible, weak or blocked→no) on the fe2f69c rescore, which reproduces compare.json exactly on the #70 rescore. #75's own measurement gives the same 0.399 | Dec 6 |
| 22 of the 37 "apply" postings hidden (25 before #70, 23 before #73, 19 after it) (notes, slide 13) | same; matches #75's own 22. #75 hid 3 reader-yes software roles outside his target titles (Software Developer, Software Engineer, Full Stack Developer) | Dec 6 |
| Strong right 2 of 2; 95% CI 34–100% (notes only, never as a rate) | same; matches #75's own 2/2. Wilson interval (Brown, Cai & DasGupta 2001), recomputed 34.2–100 | Dec 6 |
| Search experiment, AutoCV as run: 10 of 15 worth applying to (2 yes, 8 possible) (notes) | the experiment's blind labels; see "Slide 12" below (an earlier separate labelling said 12 of 15; the deck now uses only the blind one) | Dec 6 |

## Slide 9 (AI results)

Numbers supplied by the evals run on Dec 6 and recorded in `docs/EXPERIMENTS.md` (Haiku vs Sonnet,
cross-judged): right tool 100% / 100% (18 questions); right answer 94% / 100%; injection 23 of 23 each; CV
facts F1 0.89 / 0.87 (5 CVs, cv_extract v5); p95 9.7 s / 8.6 s; grounded 58% / 83% and claims backed 81% / 93%
(12 answers); about 13x cheaper: USD 0.07 vs 0.91 for the same suites (`docs/EXPERIMENTS.md`, "Cost").

## Slide 10 (under the hood)

| Number | Source |
|---|---|
| 27 routes under /v1 | the running API's `/openapi.json` at main 548e023: 27 operations under /v1, plus /health |
| Slack mock: "Dec 6 run: 2 Strong · 42 Possible"; AI Intern, Supply Chain · Toronto (Strong); Sr. Full Stack Engineer · Toronto (Possible, work permit?) | the Dec 6 rescore above; the first card is a Strong posting, the second a Possible one with an UNKNOWN work-permit gate |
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
| Lili: gates hid 3 of 15 good pairs (0.20; mechanical 0.50, data 0.33), unchanged after her taxonomy work | `ml/reports/taxonomy_gates_report.md` and `evals/history/runs.jsonl` (commit 8d2631a, run X01); re-measured 0.20 on main fe2f69c with `python -m evals.run --suite matching` |
| Lili #76 (notes only): 69 regression tests; BM25 clipped to 0–1; RRF ties use average ranks; TF-IDF cache fixed; on X01 weighted and every other scorer unchanged, hybrid RRF nDCG@10 0.8716 → 0.8954; gates still 0.20 | PR #76 body (merged Dec 7, 785ea62); re-run on 785ea62 with `python -m evals.run --suite matching`: false_exclusion_rate 0.20, weighted nDCG@10 0.9026, hybrid_rrf 0.8954. The 173-posting rescore on 785ea62 gives the same counts and labels as on 548e023 (2 Strong, 42 Possible, 26 blocked) |
| David: opentelemetry-api 1.46.0 vs fastapi 0.165.0, fixed by 1.46.1 | his comment on PR #6; the pin he suggested is not in `requirements.txt` yet |
| Carlos: a 500 on two pastes in one second; long CVs refused with 422 | PR #72 body (UNIQUE constraint on source_id built from the time in seconds); direct commit 607ba37 |

## Slide 14 (team)

The PR chips come from `gh pr list --state merged --author <login>` for each member, recounted Dec 7 after #76: Alejandro 56,
Lili 3 (#76, #13, #5), David 7, Carlos 2 (plus direct commit 607ba37), Brayan 0. Each card shows 3 PRs and a "+N more PRs" chip; the
notes list every PR.

## Slide 12 (AutoCV vs an AI agent on LinkedIn)

One job seeker (the same profile as the 173-posting run), one day (Dec 6). The experiment's write-up and data are
kept outside the repo with the run: search3 `SUMMARY.md`, `ARM4.md`, `slide_table.md`, `LLM_MODE.md`, the blind
labels (`labels.csv`, `labels_arm4.csv`) and the re-score outputs. Labels: blind AI careful-reader labels (Claude,
the team's rubric), not the person's.

| Row | Yes / possible / no (of 15) | Worth applying to | Time | Cost | Source |
|---|---|---:|---|---:|---|
| LinkedIn + Claude judge (AI agent, 3 queries, 30 job pages) | 9 / 6 / 0 | 15 | 9.9 min (512 s search + 79 s judge) | $0.02 | SUMMARY.md, slide_table.md |
| AutoCV rules, as run (15 boards, 462 postings, Claude Haiku extraction) | 2 / 8 / 5 | 10 | 49 min, almost all fetching and reading | $0.54 | SUMMARY.md, slide_table.md |
| AutoCV catalog + the same Claude judge, its 15 highest scores | 5 / 10 / 0 | 15 | 107 s of judging the same 462 | $0.25 ($0.2509) | ARM4.md |
| AutoCV rules after #75 with "Where I want to go" | 0 / 10 / 5; ML internships at #1 and #2 | 10 | seconds (re-score of saved readings) | $0 extra | re-score of the saved run with main 548e023 (variant year_dir), labelled with the same blind labels plus the unblinded extras for re-score-only jobs |
| Same, with aim_high | 0 / 11 / 4 | 11 | seconds | $0 extra | same (variant year_dir_aimhigh) |

The 548e023 re-score reproduced the branch numbers exactly (10 and 11). #3 and #4 in that list are a data
science and a data engineering role, not internships, so the slide says "#1 and #2".
Next step: optional LLM re-ranking in Phase 2 (LLM_MODE.md): rules still block, the judge re-orders the rules'
top 50; measured $0.00054 a posting judged with Haiku, about $0.03 for a first run of 50.
Limits (notes): one person, one day; AI labels from the same model family as the judge; Indeed not run; LinkedIn
searches the whole market, AutoCV 15 company boards; LinkedIn postings could not be checked as open.

### Uncertainty and outside sources for slide 12 (added Dec 7)

From the research note `RESEARCH_2026-12-07.md` (kept outside the repo); only items it marks as verified.

| Number | Where | Source |
|---|---|---|
| 15 of 15 → 95% CI 80–100% (rows 1 and 3) | on screen, grey under each count | Wilson score interval (Brown, Cai & DasGupta 2001, Statistical Science); recomputed Dec 7: 79.6–100 |
| 10 of 15 → 95% CI 42–85% (rows 2 and 4) | on screen | Wilson; recomputed 41.7–84.8 |
| 11 of 15 (aim high) → 95% CI 48–89% | notes | Wilson; recomputed 48.0–89.1 |
| Rules as run vs judge on the same 462: exact McNemar p = 0.0625 (5 discordant jobs, all one way) | notes; the reason the verdict says "points to", not "proves" | research note; 2 × 0.5^5 = 0.0625 |
| LinkedIn production: retrieve top 1,000, a small distilled LLM-family model re-ranks 250, +7.73% NDCG@10 | notes (Phase 2 line) | Borisyuk et al. 2026, arXiv 2602.07309; self-reported |
| LLM re-ranking from a BM25 order 65.8 vs from a random order 25.2 | notes (why rules first) | Sun et al., EMNLP 2023 (web passages, not jobs) |

## Slide 13 (hardest problem)

| Number | Source |
|---|---|
| Six inputs and their weights 40 / 15 / 15 / 10 / 10 / 10 | `ml/scorers.py` WEIGHTS |
| nDCG 0.905 (our formula) vs 0.903 (random forest) | `docs/EXPERIMENTS.md` model zoo table, Dec 6 |
| Only 64 rubric-generated pairs, unbalanced (5 strong, 10 possible, 49 not) | `docs/EXPERIMENTS.md`, same run |
| Recall: 22 of 37 "apply" jobs hidden | the AI-written reader labels above (19 after #73; #75 hid 3 off-target software roles); the profile is still thin (13 skills) |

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
- **Slide 7:** the old "3 of 8 Strong right" wording now cites the AI-written reader labels. The AutoCV caption
  under the degree-only chips ("4 by a gate, 9 by score") was typed by hand; it is now counted from the chip
  data, which gives 8 by score after #73.
- **After #75:** 49 → 44 worth a look (3 → 2 Strong, 46 → 42 Possible), 98 → 103 weak; slide 2 reads the 2
  Strong in about 9 min (Intern, Credit Risk left its list); slide 3 fit 86 → 89 with a direction row; slide 6
  fits 89 and 95; slide 7 Strong right 2 of 2, mix 2 / 39 / 117; hidden "apply" postings 19 → 22. The "12 of 15"
  in the slide 7 notes was the earlier labelling; it is now the blind 10 of 15, as on slide 12.
- **After #73:** 37 → 49 worth a look, 28 → 26 blocked, 108 → 98 weak; slide 7 AutoCV 1 → 2 of 4 applications;
  degree-only kept out 13 → 12; hidden "apply" postings 23 → 19.
