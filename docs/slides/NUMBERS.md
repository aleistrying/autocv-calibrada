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
| About 6 h by hand for 173 (4.1 to 7.8 h) | 2 | reading-time model over the same 173 postings: skim at ~550 wpm to the dealbreaker plus ~15 s per page, keepers read fully at 238 wpm (Brysbaert 2019, a meta-analysis of 190 studies; "190 studies" in the slide 2 notes) | Dec 6 |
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
| (notes only, a different question) 158 postings the tracker formula scored; the formula's mix 3 Strong / 57 Possible / 98 Not; AutoCV's 2 / 39 / 117 (74% Not) | the rescore joined to the person's application tracker, aggregates only; recomputed Dec 7 on main 785ea62 (tracker classes by the repo's sweep rule on combined_fit) | Dec 7 |
| On screen: of the 4 applications, the formula's shortlist has 1 (missed 3 of 4, 75%), AutoCV's 2 (missed 2 of 4, 50%); saved-only 8. Notes: Wilson 95% intervals, miss 3/4 30–95%, 2/4 15–85%; shown 1/4 5–70% | same, recomputed Dec 7 on 785ea62 (AutoCV 2 Possible + 2 Not; the formula 1 Possible + 3 Not); Wilson (Brown, Cai & DasGupta 2001): 1/4 4.6–69.9, 2/4 15.0–85.0, 3/4 30.1–95.4 | Dec 7 |
| 14 degree-only postings; AutoCV keeps 12 out (4 by gate, 8 by score); the formula shows 6 | same; the per-posting pairs recomputed on 785ea62 match the scene's DEG array | Dec 7 |
| Dashed box marked AI LABELS: "Strong right 2 of 2 · not the person's" (3 of 8 before calibration, notes) | AI-written reader labels (Claude reading all 173 postings blind to AutoCV): `labels_claude/README.md` and `compare.json`, kept outside the repo with the run | Dec 6 |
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
| 240 s: the client timeout the local model hit with hidden reasoning on (the timer counts up to it) | PR #59 body: the Ollama log shows 39 calls cut at exactly the 240 s client timeout |
| num_ctx 8192 (notes; "8k context" on screen) | PR #27: new `LLM_NUM_CTX`, default 8192; `ai/llm.py` `OllamaProvider(num_ctx=8192)` |
| Lili: gates hid 3 of 15 good pairs (0.20; mechanical 0.50, data 0.33, shown as 20%, 50%, 33%), unchanged after her taxonomy work | `ml/reports/taxonomy_gates_report.md` and `evals/history/runs.jsonl` (commit 8d2631a, run X01); re-measured 0.20 on main fe2f69c with `python -m evals.run --suite matching` |
| Lili #76 (notes only): 69 regression tests; BM25 clipped to 0–1; RRF ties use average ranks; TF-IDF cache fixed; on X01 weighted and every other scorer unchanged, hybrid RRF nDCG@10 0.8716 → 0.8954; gates still 0.20 | PR #76 body (merged Dec 7, 785ea62); re-run on 785ea62 with `python -m evals.run --suite matching`: false_exclusion_rate 0.20, weighted nDCG@10 0.9026, hybrid_rrf 0.8954. The 173-posting rescore on 785ea62 gives the same counts and labels as on 548e023 (2 Strong, 42 Possible, 26 blocked) |
| David: opentelemetry-api 1.46.0 vs fastapi 0.165.0, fixed by 1.46.1 | his comment on PR #6; the pin he suggested is not in `requirements.txt` yet |
| Carlos: a 500 on two pastes in one second; long CVs refused with 422 | PR #72 body (UNIQUE constraint on source_id built from the time in seconds); direct commit 607ba37 |

## Slide 14 (team)

The PR chips come from `gh pr list --state merged --author <login>` for each member, recounted Dec 7 after #76: Alejandro 56,
Lili 3 (#76, #13, #5), David 7, Carlos 2 (plus direct commit 607ba37), Brayan 0. Alejandro's card shows 3 chips and "+53 more PRs" (56 − 3). David's #58 note "360 px smoke test" is from its title: "full user journey and 360 px smoke test". Each card shows 3 PRs and a "+N more PRs" chip; the
notes list every PR.

## Slide 12 (AutoCV vs a scripted LinkedIn intern search; reworked Dec 7 after the independent audit)

One job seeker (the same profile as the 173-posting run), one day (Dec 6). Everything below is in the search3
experiment folder kept outside the repo with the run (paths relative to it). Labels: Claude as a careful reader
(the team's rubric), not the person's; blind to the score but not to the arm (the source was visible in the
labelling text). A row's label for a job is its blind label when one exists (`labelling/labels.csv` via
`results/pool_key.json`, `labelling/labels_arm4.csv` via `results/arm4_blind_key.json`), else the label written
after unblinding (`rescore/labels_unblinded_extra.csv`, `rescore/direction-fit/labels_unblinded_direction*.csv`).

| Row | Yes / possible / no | Worth | Find | Rank | Cost | Source |
|---|---|---:|---|---|---:|---|
| LinkedIn intern search: a Playwright script (not an AI agent), 3 fixed intern queries, LinkedIn's top 30 of 84 read, a Claude Haiku judge kept 15 (apply or maybe) | 9 / 6 / 0, all blind | 15 | 8.5 min crawl (512.5 s, deliberate anti-bot pauses) | 79 s judge | $0.02 ($0.0195, the whole LLM bill; the crawl uses no model) | `arms/arm1_linkedin/search_meta.json` (queries, jobs_found 84, detail_pages 30, wall_time_s 512.5), `arms/arm1_linkedin/rank_meta.json` (rank_wall_time_s 79.0, cost_usd 0.0195, returned 15) |
| AutoCV rules, as run: 15 big-tech boards, 462 postings, gates + weighted scorer | 2 / 8 / 5, all blind | 10 | ~18 s fetching | 48.6 min: 463 Claude Haiku extractions, one at a time (2,914.4 s of call time) | $0.54 ($0.5413) | `arms/arm3_autocv/meta.json` (ingest_s 2931.8, wall 2950.4 s = 49 min, cost_usd 0.5413), `llm_calls` table in `arms/arm3_autocv/run.db` (extract_job: 463 calls, sum of latency 2,914.4 s; ingest minus that is ~17–18 s) |
| AutoCV + the same judge: the same 462, its 15 highest scores ("top 15 by score") | 5 / 10 / 0, all blind | 15 | ~18 s (the same fetch) | 107 s judging, 6 workers (106.6 s) | $0.25 judging only ($0.2509); $0.79 with AutoCV's extraction (0.5413 + 0.2509) | `arms/arm4_catalog_claude/rank_meta.json` (workers 6, rank_wall_time_s 106.6, cost_usd 0.2509, verdicts apply 0 / maybe 1 / skip 461, returned 1), `judged.json` sorted by score: 14 of the top 15 carry "skip", 1 "maybe" |
| AutoCV rules after #75 (target-title fit) | 1 / 9 / 5 (Lyft Data Engineer is a blind yes in `labels_arm4.csv`) | 10 | saved readings | seconds (re-score) | $0 | `rescore/direction-fit/v2/year_dir.json`; 4 of its 15 have blind labels, 11 were labelled after unblinding. #1 Pinterest ML Intern 2027, #2 Lyft Software Engineer Intern, ML |
| Same, with aim_high (notes) | 1 / 10 / 4 | 11 | | | $0 | `rescore/direction-fit/v2/year_dir_aimhigh.json`; 5 of 15 blind |

Corrections from the audit (Dec 7): the LinkedIn arm is a script, not an AI agent; AutoCV's 49 min is almost all
serial extraction, not fetching (the earlier "almost all fetching and reading" was wrong); the #75 row has 1
clear yes, not 0 (an earlier lookup let an unblinded "possible" override the blind "yes"); row 3 is the judge's
15 highest scores, which is not the same selection as LinkedIn's row (under LinkedIn's rule the judge returned 1).
Pools: LinkedIn searched internships across the whole market; AutoCV's 462 have 16 intern, co-op or student
titles (regex on the titles in `judged.json`). The two top-15 lists share no job and no company; none of
LinkedIn's top-15 companies is among AutoCV's 462 (two of LinkedIn's 30 unread candidate cards were Pinterest and
Lyft). A real LLM browsing agent: estimated $0.2 (Haiku) to $1–7 (Opus), from the audit (an estimate, notes only).
Next step: optional LLM re-ranking in Phase 2 (`results/LLM_MODE.md`): rules still block, the judge re-orders the
rules' top 50; measured $0.00054 a posting judged with Haiku (`cost_per_job_usd` 0.000543), about $0.03 for 50.
Headline: "Same postings, swap the ranker: 10 → 15 worth applying. Source matters more: LinkedIn's intern search
found 9 clear yes vs AutoCV's 5" (5 = the best AutoCV row, the judge's top 15 by score).
Recomputed with a blind-first lookup over the files above on Dec 7.

### Uncertainty and outside sources for slide 12 (added Dec 7)

From the research note `RESEARCH_2026-12-07.md` (kept outside the repo); only items it marks as verified.

| Number | Where | Source |
|---|---|---|
| 15 of 15 → 95% CI 80–100% (rows 1 and 3) | on screen, grey under each count | Wilson score interval (Brown, Cai & DasGupta 2001, Statistical Science); recomputed Dec 7: 79.6–100 |
| 10 of 15 → 95% CI 42–85% (rows 2 and 4) | on screen | Wilson; recomputed 41.7–84.8 |
| 11 of 15 (aim high) → 95% CI 48–89% | notes | Wilson; recomputed 48.0–89.1 |
| Rules as run vs the judge's top 15 on the same 462: exact McNemar p = 0.0625 (5 discordant jobs, all one way) | notes; the reason the notes say "points to", not "proves" | research note; 2 × 0.5^5 = 0.0625 |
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

## Not claims (for `check_numbers.py`)

| Number | Where | Why it is not a claim |
|---|---|---|
| 8765 | slide 5 notes ("present from http://localhost:8765/..."); the app-down fallback's URL is marked `data-check-skip` | the demo server's port (`docs/slides/demo/serve.py`) |
| 555, 613 | slide 4, Ana's phone line, marked `data-check-skip` | the synthetic fixture's fake phone number, (613) 555-0142 in `data/fixtures/cv_ana.txt` |
