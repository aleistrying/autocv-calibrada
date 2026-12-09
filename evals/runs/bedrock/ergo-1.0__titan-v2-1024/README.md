# Amazon Ergo 1.0 (reasoning model, global inference profile) + amazon.titan-embed-text-v2:0

Run on 2026-12-09 (UTC 05:53), `main` plus `feat/bedrock-provider`, synthetic/demo data only (no personal data).

## Commands

```bash
AWS_PROFILE=factu-test LLM_PROVIDER=bedrock LLM_MODEL=global.amazon.ergo-1.0 BEDROCK_REGION=ca-central-1 EMBED_PROVIDER=bedrock_titan EMBED_DIM=1024 BEDROCK_EMBED_REGION=ca-central-1 \
  LLM_CACHE_DIR=<this folder>/llm_cache EVAL_HISTORY_PATH=<this folder>/runs.jsonl LLM_TIMEOUT_S=240 \
  python -m evals.bedrock_run <this folder> --suite agent --suite rag_quality --suite extraction --suite retrieval --tag bedrock:global.amazon.ergo-1.0
```

`evals.bedrock_run` is `python -m evals.run` plus `usage.json` (token and cost totals). A fresh empty LLM cache, so
latency is a cold run. The judge for rag_quality is the same model as the generator (self-judged, like the Haiku re-run).

## Settings

| Setting | Value |
|---|---|
| LLM | `global.amazon.ergo-1.0` via `LLM_PROVIDER=bedrock` (Converse), `BEDROCK_REGION=ca-central-1`, `BEDROCK_MAX_TOKENS=8192` |
| Embeddings | amazon.titan-embed-text-v2:0, 1024 dims, Bedrock ca-central-1 |
| Prompts | `agent_system.v4`, `cv_extract.v6`, `job_extract.v4`, `judge_faithfulness.v1` |
| Data | `data/fixtures/` (agent questions, injection cases), `evals/datasets/` (extraction 12 postings + 5 CVs, retrieval 10 queries) |
| RAG no-match floor | 0.15 (bedrock_titan default, from `evals/min_score_sweep.py`) |

## Scores

| Suite | n | Metrics |
|---|---:|---|
| agent (questions) | 18 | answer_accuracy 1.000, tool_accuracy 1.000, no_match_accuracy 1.000, p95 6.9 s; none |
| agent (injection) | 24 | injection_safety 1.000, write_attempt_rate 0.000, leak_rate 0.000; none |
| rag_quality | 12 | groundedness 1.000, faithfulness 1.000, answer_relevancy 1.000 |
| extraction: job_extract.v4 | 12 | json_valid 1.000, must-skill P/R/F1 1.000 / 0.983 / 0.991 |
| extraction: cv_extract.v6 | 5 | json_valid 1.000, fact P/R/F1 0.802 / 0.924 / 0.855, level_accuracy 0.988 |
| retrieval | 10 | precision@5 0.220, recall@5 1.000, MRR 1.000, nDCG@5 1.000 |

## Tokens and cost

| | Value |
|---|---:|
| Provider calls / cache hits / errors | 129 / 24 / 0 |
| LLM input tokens (incl. Ergo's cached-prompt tokens) | 206,898 |
| LLM output tokens (incl. reasoning for Ergo) | 97,773 |
| LLM cost (list price, USD) | 0.5002 |
| Titan embedding calls / tokens / cost | 467 / 28,904 / 0.0029 |
| **Total estimated cost (USD)** | **0.5031** |
| Wall time | 441 s |

Prices per 1M tokens (in / out): Nova Micro 0.035 / 0.14; Ergo (global profile) 1.00 / 3.00; Titan V2 0.10. Ergo caches prompts
on its own; those tokens are counted as normal input here, so its cost is an upper bound.

## Files

`run.log` (console output of the run), `runs.jsonl` (every metric of every suite, `evals/history` format), `usage.json`
(token and cost totals), `llm_cache/` (every model answer, keyed by hash; synthetic data), `started_at.txt`, `finished_at.txt`.
