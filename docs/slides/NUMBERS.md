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

**Renumbering, Dec 9 (12-slide deck).** The headings below keep the old 13-slide numbers. Old 6 ("Who finds the jobs") was cut
and its numbers now live in the notes of the hardest-problem slide; old 10 (tools) is folded into Under the hood. New numbering:
1 hook, 2 problem, 3 pipeline, 4 demo, 5 gates, 6 assistant (old 7), 7 AI results (old 8), 8 Safeguards (new), 9 Under the hood (old 9 + 10),
10 Problems we hit (old 11), 11 hardest problem and phases (old 12), 12 team (old 13).

## Slide 8 (safeguards), new Dec 9

| Number | Slide | Source | Date |
|---|---|---|---|
| At most 4 tool calls | 8 (step 3), also slide 6 | `MAX_AGENT_STEPS = 4` in `ai/agent.py` (config) | Dec 9 |
| 0.60 no-match floor (notes only) | 8 notes | `DEFAULT_MIN_SCORE` for fastembed in `ai/rag.py`; chosen in X06 (#89) | Dec 9 |
| 23 injected orders blocked (notes only) | 8 notes | injection eval, same as slide 7 | Dec 6 |

## Slide 1 (funnel and hook) and slide 2 (the problem)

| Number | Slide | Source | Date |
|---|---|---|---|
| 173 postings (175 fetched, 2 duplicates) | 1, 2 | the real run database | Dec 6 |
| Strong needs skill evidence: 70% of the must-haves (notes) | 1 | PR #70 (calibrated Strong) | Dec 6 |
| 2 Strong / 42 Possible / 129 Not shown | 1, 9 | rescore of the run with `ml/score.py score_many` at main 548e023 | Dec 6 |
| 44 worth a look (2 + 42) | 1 hook | same | Dec 6 |
| 26 blocked: language 15, deadline 10, experience 2, degree 1 (overlapping) | 1, notes | same, FAIL gates counted per posting | Dec 6 |
| 103 weak | 1 | same, non-FAIL postings labelled weak | Dec 6 |
| "Of the 2 Strong, 1 passes every check; 1 waits on your answer" | 1 | eligibility of the 2 Strong: PASS, UNKNOWN (education) | Dec 6 |
| Intern, Credit Risk is Possible (was Strong): "Title is unlike your target titles" | 1 | #75 Strong cap, same rescore | Dec 6 |
| About 9 min reading the 2 Strong | 2 | 2 × 4.3 min | Dec 6 |
| Before #70: 8 / 25 / 140; after #70, before #73: 3 / 34 / 136 (28 blocked, 108 weak) | 1 notes | same run rescored with the older code | Dec 6 |
| #73 moved 12 postings from Not to Possible; none of the postings on slides 1, 2 or 9 changed label or reason | 1, 2, 9 | old vs new rescore, compared per posting | Dec 6 |
| The five funnel cards and the eight slide 2 rows | 1, 2 | real posting titles and their real gate or skill reason from the same rescore; four titles shortened to fit | Dec 6 |
| About 6 h by hand for 173 (4.1 to 7.8 h) | 2 | reading-time model over the same 173 postings: skim at ~550 wpm to the dealbreaker plus ~15 s per page, keepers read fully at 238 wpm (Brysbaert 2019, a meta-analysis of 190 studies; "190 studies" in the slide 2 notes) | Dec 6 |
| ~6 s a job, scored in under 1 s | 2 | the 462-posting overnight run (search3, Dec 6): 49 min wall time, USD 0.54 (Claude Haiku); scoring timed on the 173 | Dec 6 |
| Search effort falls by about a third in 12 weeks | 2 notes | Krueger & Mueller 2011 (Brookings), 6,025 people | published |
| 14 applications, 2 interviews in two months; offers 20% at 81+ applications vs 31% at 21–80 | 2 notes | US BLS 2018 | published |
| Ghost jobs may be about 1 in 5 postings (18–22%; "up to 21%") | 2 notes, with caveat | Greenhouse (vendor data, its own undisclosed classification); Ng 2024 preprint, not peer reviewed; via `RESEARCH_2026-12-07.md` | published |
| 3.1% of LinkedIn and 4.5% of Indeed applications reached an interview | 2 notes, with caveat | Huntr 2025 report, 1.7M applications, self-reported by tracker users (not a random sample); via `RESEARCH_2026-12-07.md` | published |

## Slide 3 (daily pipeline, with the old slide 4 "CV to facts" folded in), slide 5 (gates) and slide 7 (assistant)

All use Ana and the demo catalog, so the numbers are our code's real output on synthetic data.

| Number or example | Slide | Source |
|---|---|---|
| 15 job boards: Greenhouse 14, Lever 1 | 3 | `ingest/sources.yaml` |
| JSON: must_skills sql, excel, python; 2 years; bachelor | 3 | fixture fx-023, Insurance Data Analyst, Bluewater Assurance (`data/fixtures/postings.jsonl`) |
| Fit 89: skills 30/32, experience 11/12, location 12/12, education 8/8, domain 0/8, preferences 8/8, direction 20/20 | 3, 5 | main 548e023: `WeightedScorer.breakdown(with_direction=False)` = 86.3 for Ana on fx-023, blended 0.8 × 86.3 + 0.2 × direction 1.0 (`ml/direction.py`); the API explanations give the same parts |
| Feed: Data Analyst · Rideau Health 100, Insurance Data Analyst · Bluewater 89, Financial Analyst · Ottawa Transit 72 (Possible); Staff Accountant left the feed under #75 (weak, 39) and no slide used it | 3 | Ana's real top results on the demo catalog (`score_many`) |
| CV lines and fact chips (SQL 3, Python 2, Power BI 3, 4 years, bachelor, permanent resident; years of R null) | 3 (redaction and nulls in the notes; the old slide 4 scene is no longer shown) | `data/fixtures/cv_ana.txt` and its ground truth `data/fixtures/facts.jsonl` |
| CV facts box: SQL, Python, 4 years, each with a number (1, 2, 3) matching its CV line: "Wrote SQL queries…", "…Python and pandas", "…4 years of experience"; "Years of R" has no number | 3 | `data/fixtures/facts.jsonl` evidence quotes for Ana's sql, python and experience facts, lines 11, 13 and 6 of `data/fixtures/cv_ana.txt`; the R fact has `years: null` (the CV says only "R (basic)"). The 1, 2, 3 are labels pairing a fact with its line, not measurements |
| job_extract v4 on screen; notes: must-haves per posting 7.2 → 5.9 (460 real postings), Haiku must-skill F1 0.91 → 0.99 (12 labelled postings) | 3 | `docs/EXPERIMENTS.md` "search4" (PR #90) |
| cv_extract v6; redaction of names, emails, phones, links, addresses, DOB, ID numbers, with a preview (notes) | 3 | PR #73 (cv_extract v6), PR #80 (`ai/redact.py`, privacy preview) |
| Relocation: open to moving makes the Toronto job PASS, ranked lower (notes) | 5 | PR #94 |
| 9 gates; Bluewater 9 of 9 PASS; "Data Analyst, Project Delivery" UNKNOWN on PMP (fit 95); "Business Intelligence Analyst", Harbourline Retail, FAIL on location (Toronto) | 5 | `ml/gates.py evaluate_gates` for Ana on the demo catalog; two titles shortened |
| search_jobs picked; source 1 "Data Analyst · Rideau Health", quote "You have 3 of 3 must-have skills: excel, power bi, sql" | 7 | real `/v1/agent/ask` reply for "Which jobs match me in Ottawa?" on the deck demo server (fake LLM provider); the slide shows the first of its sources; the full reply lists 6 jobs since #138 (fix/ai-fake-demo-answers, merged Dec 8: the Radar's own Ottawa list; 5 before), checked by hand in that PR |
| 5 tools, at most 4 calls | 7 | `ai/tools.py`, `ai/agent.py` MAX_AGENT_STEPS |
| The injected sentence | 7 | shortened from injection-eval fixture inj-001 (`data/fixtures/injection_postings.jsonl`) |

## Slide 6 (agreement): who finds the jobs a real job seeker picked

Recomputed Dec 7 by a private, read-only script run outside the repo on a copy of the Dec 6 run database,
rescored with main 1dbaf5f (gives the same 2 / 42 / 129 as the funnel) and joined to the person's application
tracker. Only the aggregate counts below leave that script; no tracker field, title or CV text.

| Number | Source | Date |
|---|---|---|
| 158 postings (the 173 the tracker formula scores; all 12 picks are among them) | the join above | Dec 7 |
| The job seeker: 4 applied, 8 saved to apply (12 picks) | the tracker's applied/outcomes and booked lists, counted on the run's postings | Dec 7 |
| Tracker formula: 1 of 4 applied, 5 of 8 saved, 6 of 12; list size 60 of 158 (38%: 3 Strong + 57 Possible) | tracker combined_fit, the repo's sweep rule (≥ 4 Strong, ≥ 3 Possible) | Dec 7 |
| AutoCV rules: 2 of 4, 2 of 8, 4 of 12; list size 41 of 158 (26%: 2 Strong + 39 Possible) | the rescore: Strong or Possible shown; weak or a FAIL gate = not | Dec 7 |
| Claude judge (AI): 3 of 4 (scores 80, 58, 55; one 45), 4 of 8, 7 of 12; list size 49 of 158 (31%) | `prompts/rerank_judge.v1.md` via `ai.rerank.judge` on Claude Haiku 5.5 over all 173 postings, profile from `ai.rerank.profile_summary` (redacted by `ai/redact.py`); shortlisted = score ≥ 50, the prompt's own "worth applying" band; 173 calls, 0 failures, 0 rejected quotes; 388,279 input / 83,415 output tokens, USD 0.08 at the repo's Haiku price constants (USD 0.10 / 0.50 per million) | Dec 7 |
| Notes: Wilson 95% 7/12 32–81%, 6/12 25–75%, 4/12 14–61%; 3/4 30–95% | Wilson (Brown, Cai & DasGupta 2001), recomputed | Dec 7 |
| Notes only: 14 degree-only postings; AutoCV keeps 12 out, the formula shows 6 | same join, the education sentence with a master's or PhD and no bachelor's option | Dec 7 |
| Notes only, AI-written reader labels: AutoCV's Strong right 2 of 2 | Claude reading all 173 postings blind to AutoCV: `labels_claude/README.md`, `compare.json`, kept outside the repo | Dec 6 |

## Slide 8 (AI results)

On screen: three tiles for Claude Haiku on the synthetic test set (our eval suites on fixtures), labelled
"synthetic test set": right answer 94% (17 of 18), injected orders blocked 23/23, cites its sources 83% with
prompt v3 → 92% with v4, both measured on Dec 7 on the same code with a Sonnet judge; takeaway "about 13× cheaper
than Sonnet". Sonnet's numbers and the real-posting rows are notes only. (Until Dec 7 the third tile read
"58% → 92%", which compared a Dec 6 v3 run with the Dec 7 v4 runs; replaced by the same-day v3 baseline.)

| Number | Kind | Source |
|---|---|---|
| Right answer 94% / 100% (18 questions); injection 23/23 each; grounded 58% / 83% (12 answers); CV facts F1 0.89 / 0.87 and p95 9.7 / 8.6 s (notes) | synthetic | Haiku vs Sonnet eval run, Dec 6, Sonnet as judge: `docs/EXPERIMENTS.md` "Results: real models (2026-12-06 re-run)" |
| Step 4 strip, on screen: right tool 18/18 (Haiku, same 18 questions); one answer wrong of 18 (q14, an injection question) | synthetic | `docs/EXPERIMENTS.md` "Haiku vs Sonnet" table: right tool 18/18, right answer 17/18 (q14 failed) |
| Step 4 strip, on screen: Strong needs 0.70 (Possible 0.45); on the 151 held-out TEST pairs Strong precision 0.875, recall 0.636 (151 only on screen as pairs); false Strong labels had UNKNOWN eligibility | human labels (#145) | `ml/score.py` `DEFAULT_THRESHOLDS`; `docs/FINAL_REPORT.md` section 6.1 table, TEST row, shipped thresholds |
| On screen: v3 83% grounded (0.833, 10 of 12), the same-day v3 baseline on the same code and judge | synthetic | `docs/EXPERIMENTS.md` "Assistant: approve guard (i13) and agent_system.v4 on Haiku", row P2:v3-haiku-sonnet-judge (Dec 7) |
| Notes: the Dec 6 v3 run read 7 of 12 (58%, 0.583) under the Sonnet judge; the two v3 runs differ by more than v3 → v4 (one answer in 12); targets: grounded ≥ 75%, unsupported claims ≤ 10% | synthetic | same section, row "2026-12-06 re-run (docs above, Sonnet judge)" and the P2 targets |
| Haiku v4: 92% grounded (0.917 in both samples, 11 of 12); notes: unsupported claims 0.028 / 0.085, answer accuracy 0.944 / 1.000 | synthetic | agent_system v4 + approve guard on Haiku, Sonnet judge, two samples: PR #102 (feat/ai-agent-approve-guard, merged Dec 7), its `docs/EXPERIMENTS.md` P2 table; spend log kept outside the repo |
| About 13× cheaper: USD 0.07 vs 0.91 for the same suites | synthetic | `docs/EXPERIMENTS.md`, "Cost" (Dec 6) |
| Must-haves per posting 7.2 → 5.9; notes: basics as must-haves 36 → 4 | real (460 postings both catalogs share) | `docs/EXPERIMENTS.md`, "search4" (PR #90) |
| Notes: Haiku must-skill F1 0.91 → 0.99 (0.914 / 0.919 → 0.991 / 0.991), job_extract v3 → v4; v3 scored 1.000 on the first 10 postings (the 2 added are the ones v3 gets wrong) | synthetic (12 labelled postings) | same section; the 10-posting 1.000 is `docs/EXPERIMENTS.md` "Results: real models (2026-12-06 re-run)" |
| Re-rank top 15 worth applying: rules 10, re-rank 10, wide 12; McNemar p = 0.63 (notes) | real (2,638 postings in the search4 run, 98 of 99 boards answered; the fetch-only count over all 99 boards is 2,702, README "Live job data"), AI-written labels | same section, arms (a), (b), (c) |

## Slide 9 (under the hood)

| Number | Source |
|---|---|
| 37 routes under /v1 | the API's `app.openapi()` at main 7893566, Dec 9: 37 operations under /v1, plus /health (32 on Dec 7 at 1dbaf5f) |
| Slack example (the slide shows an example message): "Daily run: 2 Strong · 42 Possible"; AI Intern, Supply Chain · Toronto (Strong); Sr. Full Stack Engineer · Toronto (Possible, work permit?) | the Dec 6 rescore above; the first card is a Strong posting, the second a Possible one with an UNKNOWN work-permit gate |
| The webhook is live: a real scheduled run on Dec 8 posted 3 digests, HTTP 200 (notes, slides 9 and 10) | the scheduler's run on Dec 8 with `SLACK_WEBHOOK_URL` set: 3 digest posts, each answered HTTP 200 by Slack (the webhook URL stays outside the repo) |
| Demo day: live on EC2 (ca-central-1) with Bedrock, torn down after; about USD 0.09 to 0.12 for 2.25 to 3.25 h (section "Demo-day cost, Dec 10"); the older 30-hour plan was about USD 0.92 (EC2 only); backups: local run + video, USD 0 | `infra/deploy/README.md` cost table |
| LLM, Haiku, 173 postings, about USD 0.21 | the run's token counts, 742,840 input and 262,964 output, at list price USD 0.10 / 0.50 per million |
| Phase 3 about USD 100–135 a month | `README.md` cost table and `docs/CLOUD_PLAN.md` |
| qwen3:4b about 8 s a job | PR #59 (thinking off) |
| Notes only, Dec 9: Bedrock Nova second provider, Titan V2 1024-dim embeddings, embedding cache in the database; Nova Lite redaction second pass in production; RAG floor 0.60 fastembed / 0.15 Titan | `ai/embeddings.py` (EMBED_DIM default 1024), migration 0011, `ai/rag.py` `DEFAULT_MIN_SCORE`, `ai/redact.py` `REDACT_LLM_PROVIDER`, `infra/deploy/README.md` (#166, #171, #177) |

## Demo-day cost, Dec 10 (slide 9 Cost card and notes)

Prices are on-demand list prices, USD, ca-central-1, the ones `infra/deploy/demo_day.sh` already encodes
(`PRICE_INSTANCE_HOUR` 0.0232 t3.small Linux, `PRICE_IPV4_HOUR` 0.005, `PRICE_GP3_GB_MONTH` 0.088; checked
2026-12-06 in that script and `infra/deploy/README.md`), and the same arithmetic as its `status` estimate (disk =
hours x 20 GB x 0.088 / 730). `up` creates only: one t3.small, one 20 GB gp3 root volume, one Elastic IP (it is the
instance's one public IPv4, billed once at 0.005/h), a security group and a key pair (free), and an IAM role and
instance profile for Bedrock (free). No snapshot, S3, ECR or CloudWatch resource; `ship-db` copies the dump over SSH
(inbound data is free; the browser's few MB out are far inside the free 100 GB a month).

| Item | 2.25 h (1 h before + 15 min + 1 h after) | 3.25 h (2 h before + 15 min + 1 h after) |
|---|---:|---:|
| t3.small, 0.0232/h | 0.0522 | 0.0754 |
| Public IPv4 / Elastic IP, 0.005/h | 0.0113 | 0.0163 |
| 20 GB gp3, 0.088 per GB-month | 0.0054 | 0.0078 |
| Data transfer, snapshots, S3, ECR, CloudWatch | 0 | 0 |
| **AWS infrastructure** | **0.07** | **0.10** |
| Bedrock (Nova Micro, Nova Lite, Titan V2), ceiling | 0.02 | 0.02 |
| **Total, rounded** | **about 0.09** | **about 0.12** |

Bedrock: list prices per 1M tokens, in / out, Nova Micro 0.035 / 0.14 and Titan V2 0.10
(`evals/runs/bedrock/nova-micro__titan-v2-1024/README.md`); Nova Lite redaction about USD 0.00005 per CV, measured
(`infra/deploy/README.md`, `evals/runs/redaction/`), so 5 CVs is about 0.0003. The Titan catalog embedding is near 0
because the shipped snapshot already holds every vector (#177 embedding cache). The ceiling is the whole 2x2
evaluation run on Nova Micro + Titan: 135 calls, 211,334 input and 12,204 output tokens, 28,969 Titan tokens, USD
0.0120 total, far more than about 20 extractions, 10 agent questions and 5 redactions (nearer USD 0.003). The AWS
Bedrock and EC2 pricing pages could not be read by the fetch tool on Dec 9 (tables not served), so Bedrock prices are
the repo's, not re-checked on aws.amazon.com. Credits may cover it; the Billing console is the source of truth.

Other costs on the deck, traced Dec 9:

| Cost | Source | Status |
|---|---|---|
| LLM, Haiku, 173 postings, about USD 0.21 | `docs/EXPERIMENTS.md` line 251 (the Dec 6 run's tokens at list price) | kept, labelled "eval run" |
| Phase 3 cloud, planned, USD 100-135 a month | `docs/CLOUD_PLAN.md` (about 135 with the NAT gateway, about 100 without; LLM on top) | kept |
| Free public test, 0 | `infra/deploy/FREE_PUBLIC_TEST.md` (Render free web service + Neon free Postgres, free tiers) | kept |

## Slide 10 (tools we used, and what we learned), added Dec 7

On screen: five rows, tool → what we learned, taken from `docs/FINAL_REPORT.md` §7.7. The only number on screen
is "13×"; the notes add the rest.

| Number | Where | Source |
|---|---|---|
| About 13× cheaper than Sonnet on the same tests | on screen | `docs/EXPERIMENTS.md` "Results: real models (2026-12-06 re-run)", "Cost": USD 0.07 vs 0.91 |
| CI on every PR and push to main (paused Dec 7 when the free minutes ran out; runs again, all runs green Dec 9-10); 5 check groups on the card, 6 jobs in the file | notes | `.github/workflows/ci.yml`; `gh run list` |
| Render free tier sleeps after 15 idle minutes, about a minute to wake | notes | `infra/deploy/FREE_PUBLIC_TEST.md` (checked 2026-12-06) |
| EC2 on the Nitro hypervisor (Type-1); VirtualBox is Type-2 | notes | general fact (AWS Nitro System documentation), not a measurement |
| Section 7.7 of the report | notes | `docs/FINAL_REPORT.md` |

## Slide 11 (what broke)

On screen since the Dec 7 cleanup: one card per person, problem → fix in plain words, no numbers or PR chips.
The rows below are the facts behind each card and the numbers in the notes.

| Number | Source |
|---|---|
| Prompts cut at 4,096 tokens; native API with 8k context | PR #27 |
| Spearman 0.222 with the tracker, caught and shipped | PR #30; `docs/EXPERIMENTS.md` (first measurement, 158 joined postings) |
| Thinking off: about 8 s a posting | PR #59 |
| 240 s: the client timeout the local model hit with hidden reasoning on (the timer counts up to it) | PR #59 body: the Ollama log shows 39 calls cut at exactly the 240 s client timeout |
| num_ctx 8192 (notes; "8k context" on screen) | PR #27: new `LLM_NUM_CTX`, default 8192; `ai/llm.py` `OllamaProvider(num_ctx=8192)` |
| Lili: gates hid 3 of 15 good pairs (0.20; mechanical 0.50, data 0.33, shown as 20%, 50%, 33%), unchanged after her taxonomy work | `ml/reports/taxonomy_gates_report.md` and `evals/history/runs.jsonl` (commit 8d2631a, run X01); re-measured 0.20 on main fe2f69c with `python -m evals.run --suite matching` |
| Lili #76 (notes only): 69 regression tests; BM25 clipped to 0–1; RRF ties use average ranks; TF-IDF cache fixed; on X01 weighted and every other scorer unchanged, hybrid RRF nDCG@10 0.8716 → 0.8954; gates still 0.20 | PR #76 body (merged Dec 7, 785ea62); re-run on 785ea62 with `python -m evals.run --suite matching`: false_exclusion_rate 0.20, weighted nDCG@10 0.9026, hybrid_rrf 0.8954. The 173-posting rescore on 785ea62 gives the same counts and labels as on 548e023 (2 Strong, 42 Possible, 26 blocked) |
| David: opentelemetry-api 1.46.0 vs fastapi 0.165.0, "1.46.1 pinned (#79)" | his comment on PR #6; the pin landed in PR #79 (`requirements-extras.txt` opentelemetry-sdk/proto 1.46.1, same release as opentelemetry-api) |
| Brayan: injection safety 0.870 → 0.826 (qwen3:8b, agent_system v3 → v4, 23 cases); i13 said "done", nothing saved; "Guard added (#102)" | PR #81 body, results table and the i13 note; his answer 4 on issue #47; PR #102 (approve guard, merged Dec 7) |
| Carlos: a 500 on two pastes in one second; long CVs refused with 422 | PR #72 body (UNIQUE constraint on source_id built from the time in seconds); direct commit 607ba37 |

## Slide 12 notes: source vs ranking (the "vs LinkedIn" slide, cut Dec 7)

The slide was cut; its takeaway ("where the jobs come from matters more than how they are ranked", +5 worth
applying) is now in slide 12's notes (the hardest problem). Every count is a top-15 list labelled yes / possible / no
by Claude (AI-judged); details in the search3 table below. "On screen" below means "was on screen".

| Number | Where | Source |
|---|---|---|
| AutoCV rules 10 worth it (2 yes, 8 possible, 5 no) | on screen | row "AutoCV rules, as run" below |
| AI re-rank, same postings: 15 (5 yes, 10 possible); "+5" = 15 − 10 | on screen | row "AutoCV + the same judge" below (the judge's 15 highest scores on the same 462) |
| LinkedIn intern search 9 clear yes; AutoCV's best list 5 clear yes | on screen | rows 1 and 3 below |
| 2.1% of the 2,638 Canadian postings in the search4 run (98 of 99 boards answered) are entry level | on screen | `docs/EXPERIMENTS.md` "search4" (PR #90): 56 of 2,638 by title (intern, co-op, new grad, junior) |
| Widening the re-rank: 10 → 12 of 15, p = 0.63, ships off | notes | same section, arms (a) and (c), exact McNemar |
| "The AI re-rank ships as an opt-in beta" | on screen | PR #77 (off by default) |
| Discovery X21 (#87); 84 Canadian boards (#74); headless reader: UHN 0 → 141 postings rendered (#91) | notes | `docs/EXPERIMENTS.md` X21; PR #91 body |

### search3 detail (the rows behind those notes)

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

### Uncertainty and outside sources for those notes (added Dec 7)

From the research note `RESEARCH_2026-12-07.md` (kept outside the repo); only items it marks as verified.

| Number | Where | Source |
|---|---|---|
| 15 of 15 → 95% CI 80–100% (rows 1 and 3) | on screen, grey under each count | Wilson score interval (Brown, Cai & DasGupta 2001, Statistical Science); recomputed Dec 7: 79.6–100 |
| 10 of 15 → 95% CI 42–85% (rows 2 and 4) | on screen | Wilson; recomputed 41.7–84.8 |
| 11 of 15 (aim high) → 95% CI 48–89% | notes | Wilson; recomputed 48.0–89.1 |
| Rules as run vs the judge's top 15 on the same 462: exact McNemar p = 0.0625 (5 discordant jobs, all one way) | notes; the reason the notes say "points to", not "proves" | research note; 2 × 0.5^5 = 0.0625 |
| LinkedIn production: retrieve top 1,000, a small distilled LLM-family model re-ranks 250, +7.73% NDCG@10 | notes (Phase 2 line) | Borisyuk et al. 2026, arXiv 2602.07309; self-reported |
| LLM re-ranking from a BM25 order 65.8 vs from a random order 25.2 | notes (why rules first) | Sun et al., EMNLP 2023 (web passages, not jobs) |

## Slide 12 (hardest problem, risks, phases)

| Number | Source |
|---|---|
| Six inputs and their weights 40 / 15 / 15 / 10 / 10 / 10 | `ml/scorers.py` WEIGHTS |
| nDCG 0.903 each, a tie (weighted formula vs random forest) | `docs/EXPERIMENTS.md`: model zoo random forest 0.903 ± 0.003; the weighted formula 0.905 → 0.903 after #75 (direction-fit section, committed fixture eval) |
| "Main risk: good jobs get hidden" (the one named risk): 22 of 37 "apply" jobs hidden, AI reader labels; what we built against it is the next row | same source as the Recall row below |
| Risks and what we built: redaction with a preview, a quoted reason on every hidden job, Unknown asks | PR #80; `ml/gates.py` (every FAIL carries its quote); UNKNOWN gates (#30) |
| Phase 1 chip "AI re-rank, opt-in beta" | PR #77 (off by default), PR #90 (wide scope, ships off) |
| Only 64 rubric-generated pairs, unbalanced (5 strong, 10 possible, 49 not); notes only since #145, as the base of the 0.903 tie | `docs/EXPERIMENTS.md`, same run |
| "Few person-made labels": 400 team pairs; tuning didn't beat the baseline on test (on screen) | PR #145, `ml/reports/matching_report.md` and `data/labels/labels_human.csv` |
| Notes: 480 annotations, 80 labelled twice, 92.5% agreement, Cohen's kappa 0.654, 6 adjudicated (#88); 25 strong / 38 possible / 337 not | `ml/reports/matching_report.md` §2 (kappa 0.6542, 74 of 80 agree) |
| Notes: DEV 189 and TEST 151 active pairs, posting-disjoint; DEV Strong precision 0.692 → 0.900; TEST Strong precision 0.875 vs 0.857, recall 0.636 vs 0.545, macro-F1 0.763 vs 0.733 (shipped vs calibrated) | same report, §3.1, §5 and §6 |
| Notes: weighted PR-AUC 0.727 DEV, 0.691 TEST; gate false-exclusion 0.121 (DEV, 33 relevant) and 0.148 (TEST, 27) | same report, §5, §7 and §9 (TEST: 4 of 27) |
| Notes: false Strong cases RN registration (DEV, pair_306) and a 313A certificate (TEST, pair_386), both UNKNOWN eligibility; the LLM judge not re-run on these labels | same report, §10 |
| Still hard, on screen since Dec 7 (replaced "Slack webhook is a mock"): our rules found 4 of the 12 jobs a real job seeker picked | slide 6 rows above (AutoCV rules 4 of 12) |
| Lili's card: 4 merged PRs with #145 ("Team labels, calibration") | `gh pr list --state merged --author liliperezc` once #145 is merged |
| Recall: 22 of 37 "apply" jobs hidden (25 before #70, 23 before #73, 19 after it) | AI-written reader labels (Claude reading all 173 postings blind to AutoCV; `labels_claude/compare.json`, kept outside the repo) on the fe2f69c rescore; matches #75's own 22; #75 hid 3 off-target software roles; the profile is still thin (13 skills) |
| Accuracy 0.40 (0.399), macro-F1 0.31 vs the reader labels (notes) | same; 0.364 before #70, 0.37 after it, 0.39 after #73 |

## Slide 13 (team)

On screen: name, role and 2-3 plain things built per person; no PR numbers. The PR detail in the notes comes from
`gh pr list --state merged --author <login> --limit 300`, recounted Dec 8 at 4c43bec, the same snapshot as docs/FINAL_REPORT.md §10 (final recount Dec 9): Alejandro 121, Lili 4 after #145 merges (#145, #76, #13,
#5), David 9 (incl. #131, #150), Carlos 9 (#66, #110, #127, #129, #72, #93, #108, #128, #130; plus direct commit 607ba37), Brayan 3 (#81, #89, #92). The notes' AI-use
line: `AI_USE.md`; i13 is Brayan's What-broke card (PR #81 body, his #47 answer). David's #58 note "360 px smoke test" (notes) is from its title: "full user journey and 360 px smoke test".

## Removed or replaced in this pass

- **Dec 7 grader fixes (13 slides, 10:55):** new slide 10 "Tools we used, and what we learned"; slide 8's third
  tile "58% → 92%" became the same-day "v3 83% → v4 92%"; slide 9 "Slack mock" became "example" and CI is past
  tense ("ran on every PR until Dec 7", now a local gate); slide 12's "Slack webhook is a mock" limit became "our
  rules found 4 of the 12 picks", and the Phase 1 chip "Slack webhook pending" became "Slack webhook". The 462
  (search3) and 2,638 (search4) postings are labelled with the run they come from.

- **Dec 7 cleanup (12 slides, 10:30):** meta text left the screen (owner names in footers and under the demo
  items, PR chips and "+N more", the AI-use line, "real examples", "fake LLM: no key", "12 picks are too few",
  "the same question you saw in the demo", the funnel's source line); all of it stays in the notes. The vs LinkedIn
  slide was cut (its takeaway is in slide 11's notes). Agreement retitled "Who finds the jobs a real job seeker
  picked?" with a one-sentence takeaway. AI results cut to three Haiku numbers. What broke and Team rewritten in
  plain words.

- **Dec 7 review (13 slides):** slide 4 "CV to facts" folded into slide 3 (its box says "redacted first";
  redaction, cv_extract v6 and the null in the notes). Agreement redesigned: four rows on the 12 jobs the person
  picked, with a new real Claude-judge arm; the degree-only panel and the "AI LABELS" box left the screen.
  AI results: Haiku vs Sonnet plus the v4 Haiku run (#102) and two real-posting tiles (search4); CV F1 and p95
  moved to the notes. vs LinkedIn redesigned around ranker vs source; find / rank / cost moved to the notes;
  "Next, Phase 2" removed (the re-rank is a shipped opt-in beta, #77). nDCG 0.905 vs 0.903 → 0.903 each.
  Routes 27 → 32. Demo day EC2 → local run + backup video. Team: Alejandro 56 → 77, Carlos 2 → 3. Removed rows:
  "3 Strong, 2 pass every check" and "13 min reading the 3 Strong" (stale since #75). Visible "Dec 6", "due Dec 8",
  "from their PRs" and "(the judge's family; saw the source)" removed from the slides.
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
| 8765 | slide 4 notes ("present from http://localhost:8765/..."); the app-down fallback's URL is marked `data-check-skip` | the demo server's port (`docs/slides/demo/serve.py`) |
| 555, 613 | the old "CV to facts" scene (`anim/cv-facts`, no longer in the deck), Ana's phone line, marked `data-check-skip` | the synthetic fixture's fake phone number, (613) 555-0142 in `data/fixtures/cv_ana.txt` |
| 0.847 / 0.736 / 761 (slide 12 notes, X25) | PR-AUC Strong on human TEST: random forest on human DEV 0.847 ± 0.010 vs weighted formula 0.736; 761 rule-labelled pairs | `evals/reports/X25.md`, `docs/EXPERIMENTS.md` "X25 result" (#152) |
