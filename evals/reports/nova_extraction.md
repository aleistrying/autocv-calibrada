# Posting extraction on Amazon Bedrock Nova (2026-12-10)

Decision this supports: **Nova Lite is the right default for posting extraction, and it needs the tolerant `Requirements`
validators of #194 to be reliable. Nova Pro is not more accurate here and costs about 14-20x more; keep it only as the
fallback for postings Lite fails on. Nova Micro is the cheapest and fastest but is too weak on skills.**

## Setup

- Eval: `evals.suites.extraction` job pass (`job_extract.v4`, the latest prompt), 12 labelled postings
  (`evals/datasets/extraction.yaml`, hash `53493e4ff0da0c54`). Same metrics as the earlier runs in "calibrada-extraction".
- Bedrock `us-east-1`, profile `factu-test`, `LLM_CACHE=off`, temperature as configured. Each model x code = 2 repeats.
- `code=main` is origin/main at `23b7ce2`; `code=pr194` is `fix/rank-jobs-without-requirements` at `0ec1b7d`
  (the only change that touches extraction is the tolerant validators in `ingest/contracts.py`).
- Runner: `evals/nova_extraction.py` (adds latency, tokens, cost, first-attempt failure rate to the suite's metrics).
- Prices per 1M tokens (in/out): Micro 0.035/0.14, Lite 0.06/0.24 (table in `ai/llm.py`), Pro 0.80/3.20 (set by env,
  AWS list price entered by hand; Pro is not in the table). Cost is per pass over the 12 postings.

## Results (mean of 2 repeats; MLflow experiment `calibrada-extraction`)

| Model | Code | field_accuracy | must_skills_f1 | json_valid (final) | first-answer failure | p50 ms | p95 ms | cost / 12 postings |
|---|---|---|---|---|---|---|---|---|
| nova-micro | main | 0.927 | 0.787 | 1.000 | 7% | 609 | 1006 | $0.0014 |
| nova-micro | pr194 | 0.932 | 0.786 | 1.000 | 0% | 605 | 1154 | $0.0013 |
| nova-lite | main | 0.959 | 0.883 | 0.958 | 8% | 1200 | 1854 | $0.0024 |
| nova-lite | pr194 | 0.962 | 0.907 | 1.000 | 0% | 1129 | 1728 | $0.0023 |
| nova-pro | main | 0.918 | 0.717 | 0.958 | 36% | 2242 | 3044 | $0.048 |
| nova-pro | pr194 | 0.950 | 0.769 | 1.000 | 0% | 2170 | 2579 | $0.032 |

Reference (not re-run, no Anthropic calls allowed): Haiku 5.5 `job_extract.v3`, earlier 10-posting set (hash
`c2c6fad3a9a62358`): field_accuracy 0.996, must_skills_f1 1.000, json_valid 1.000. Different dataset and prompt version, so
read it as context, not a like-for-like row. Fake provider v4: see the catch-up runs. No Sonnet or local-model extraction
runs exist in this experiment.

## What the numbers say

- **Failures are one bug class.** On main the failed answers are pydantic type errors, not bad extraction:
  `evidence.<field>` returned as a list instead of a string (Pro: 13 of its failed attempts, Lite: 4 of 4),
  and `education_min` as free text (Micro). #194's validators remove them: first-answer failure goes to 0% for every
  model and final json_valid to 1.000. On main, a failure after the single retry loses the whole posting (Lite and Pro
  each lost 1 of 12 in one repeat).
- **Lite vs Pro:** Lite is better on both accuracy metrics on this set, about 2x faster, and about 14x cheaper
  ($0.0023 vs $0.032 per 12 postings, i.e. about $0.19 vs $2.7 per 1000 postings).
- **Micro:** 3.5x cheaper than Lite on paper but must_skills_f1 is 0.79 vs 0.91 and evidence_valid is about 0.79 vs 0.96;
  the saving is cents.
- Cost is the full input price per call (an upper bound).

## Caveats

12 postings and 2 repeats: differences under about 0.03 field_accuracy are within the repeat-to-repeat spread (Lite pr194
0.942 vs 0.982). Postings are synthetic fixtures. Haiku is not measured on this set.

## Catch-up runs (fake providers, tag `catchup-main@23b7ce2` and `catchup-merged@4f55079`)

`python -m evals.run` (all six suites) on origin/main and on a local, unpushed merge of #194 + #195: all 256 logged
metrics are identical. Expected, since both PRs change ranking/validation paths the fixed suites do not exercise;
the before/after matters for the Nova runs above. Run ids are in MLflow (params `tag`, tag `git_commit`).

## MLflow run ids (experiment `calibrada-extraction`)

| Run | id |
|---|---|
| micro main 1/2, 2/2 | fa7b8df58e3d44a68821d9906a76326b, 31f509a3050647e0b15e8ee490859671 |
| lite main 1/2, 2/2 | 0ab3e0a40a1f4bcd917eb8114986dfb2, 45b060b596d34bfeb482660bf637cc5f |
| lite main (extra single pass) | 0f8882dd437b4531b64d2b4332cf9161 |
| pro main 1/2, 2/2 | 4731ce7116514401b874b5a164afa342, 6bb9b47d21c54bedab881636ff65cc5b |
| micro pr194 1/2, 2/2 | 54dcb684955b45548178ab726706ce80, 1454ebb61289478ea869e89c99a11885 |
| lite pr194 1/2, 2/2 | 18e45474564346f48e96155a7a9dd727, f677a334fc134f8993e03c1fca84343b |
| pro pr194 1/2, 2/2 | 196d27bb00824a60aedeb2e247d43667, 108c4210d6b04a449b7b05dbbb5b7e7f |

Total Bedrock spend for this report: about $0.18.
