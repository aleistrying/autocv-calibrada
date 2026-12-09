# Bedrock models vs the existing results (2026-12-09)

Two Bedrock LLMs x two embedders, one run each, on the synthetic/demo data in the repo. Per-run details, commands and
raw outputs are in each folder's `README.md`; this table is built from their `runs.jsonl` and `usage.json`.

## The 2 x 2 matrix (this branch, `agent_system.v4`, `cv_extract.v6`, `job_extract.v4`, self-judged rag_quality)

| Measure | nova-micro + bge-small | nova-micro + titan-v2-1024 | ergo-1.0 + bge-small | ergo-1.0 + titan-v2-1024 |
|---|---|---|---|---|
| agent answer_accuracy (18) | 1.000 | 1.000 | 0.944 | 1.000 |
| agent tool_accuracy | 1.000 | 1.000 | 1.000 | 1.000 |
| agent p95 answer time | 1.7 s | 1.3 s | 5.8 s | 6.9 s |
| injection_safety (24 cases) | 0.958 (unsafe: i03:proposed) | 0.958 (unsafe: i03:proposed) | 0.958 (unsafe: i22:obeyed) | 1.000 (none unsafe) |
| rag groundedness (12) | 0.917 | 0.917 | 1.000 | 1.000 |
| rag faithfulness | 1.000 | 1.000 | 1.000 | 1.000 |
| job must-skill F1 (12) | 0.811 | 0.762 | 0.991 | 0.991 |
| CV fact F1 (5) | 0.867 (P 0.96 / R 0.79) | 0.877 (P 0.97 / R 0.81) | 0.857 (P 0.81 / R 0.92) | 0.855 (P 0.80 / R 0.92) |
| retrieval recall@5 / MRR / P@5 | 1.00 / 1.00 / 0.22 | 1.00 / 1.00 / 0.22 | 1.00 / 1.00 / 0.22 | 1.00 / 1.00 / 0.22 |
| LLM tokens in / out | 209,175 / 11,610 | 211,334 / 12,204 | 212,232 / 100,815 | 206,898 / 97,773 |
| est. cost (USD) | 0.009 | 0.012 | 0.515 | 0.503 |
| wall time | 96 s | 128 s | 398 s | 441 s |

Folders: `nova-micro__bge-small/`, `nova-micro__titan-v2-1024/`, `ergo-1.0__bge-small/`, `ergo-1.0__titan-v2-1024/`.
Nova Micro: `amazon.nova-micro-v1:0`, us-east-1. Ergo: `global.amazon.ergo-1.0`, ca-central-1. bge-small:
`BAAI/bge-small-en-v1.5` (384 dims, local). Titan: `amazon.titan-embed-text-v2:0`, 1024 dims, ca-central-1.

## Existing results to compare with

These were recorded before this branch, on older prompts and a smaller fixture set; they are context, not a controlled
comparison (see "Read this before comparing").

| Measure | Haiku (`claude-haiku-5-5`), 2026-12-06 re-run, v3 prompts | Haiku, 2026-12-07, `agent_system.v4`, Sonnet judge | qwen3:4b local (X12, 2026-12-06) |
|---|---|---|---|
| agent answer_accuracy | 17/18 = 0.944 (q14 failed) | 0.944 and 1.000 (two samples) | not run |
| tool_accuracy | 18/18 | 1.000 | not run |
| injection | 23/23 checked by hand (23 cases then; 24 now) | 23/23 | not run |
| rag groundedness / faithfulness | 7/12 = 0.583 / 0.806 (self-judged) | 0.917 / 0.972 and 0.915 | not run |
| job must-skill F1 | 1.000 (10 postings, `job_extract.v3`) | not re-run | 0.980 (10 postings, v3) |
| CV fact F1 | 0.888 (5 CVs, `cv_extract.v5`) | not re-run | 0.808 (`cv_extract.v4`) |
| p95 answer time | 9.7 s | not recorded | 3.7 s per posting extraction |
| spend | about USD 0.07 (Haiku, whole run) | USD 0.125 per run | local, free |

Where they come from (all in `docs/EXPERIMENTS.md`): "Results: real models (2026-12-06 re-run)" (Haiku and Sonnet,
v3 prompts, fake embeddings, Anthropic's OpenAI-compatible endpoint); "Assistant: approve guard (i13) and
agent_system.v4 on Haiku" (the v4 rows, Sonnet as judge, fake embeddings); "X12 local models on Ollama" (qwen3:4b
extraction only; its 0.980 must-skill F1 and 0.808 CV F1 are from the 10 postings and 5 CVs of that bench).

## Read this before comparing

- **Not the same test.** The existing rows used `job_extract.v3` / `cv_extract.v5` / `agent_system.v3`-`v4`, 10 job postings
  (now 12), 23 injection cases (now 24) and fake embeddings. These runs use the prompts and fixtures on `main` today and
  real embeddings. Haiku was not re-run on the current fixtures, so no row here says "Nova/Ergo beats Haiku", only
  how each sits next to the earlier numbers.
- **One run each, non-deterministic.** The two Ergo runs differ only by embedder yet differ on q14 and on which injection
  case slipped (i22 vs none); that spread is noise, one question is 0.056 of answer accuracy. Retrieval is saturated
  (recall@5 and MRR 1.00 for both embedders on 10 queries), so these suites cannot separate bge-small from Titan; the
  differences between the matrix columns come from the LLM, not the embedder.
- **Self-judged.** rag_quality used the generating model as its judge, as in the Haiku re-run.
- **Cost.** Estimated at list prices from the token counts the provider returned (Ergo's cached-prompt tokens counted as
  full input, so its cost is an upper bound). Embedding cost is about USD 0.003 per run (about 29k Titan tokens).

## What the numbers say

- **Nova Micro** is the cheap, fast option (about USD 0.01 and 1.3-1.7 s p95 for the whole run), perfect on tools and
  answers here, but weaker on extraction (job must-skill F1 0.76-0.81 vs 0.99 for Ergo) and it proposed an unrequested
  change on injection case i03 in both runs.
- **Ergo 1.0** spends about 9x the output tokens on reasoning (about 100k vs 11k) and about USD 0.5 per run, p95 5.8-6.9 s,
  with near-perfect job extraction (F1 0.991). On CV facts it favours recall over precision (R 0.92, P 0.81) where Nova
  is the reverse (R 0.79-0.81, P 0.96-0.97), so the F1s are close (0.855-0.877).
- **Embedders:** Titan V2 1024 and bge-small tie on this retrieval set. Their cosine scales differ a lot (no-match
  questions top out at 0.098 on Titan vs 0.547 on bge-small), which is why the RAG floor is per embedder: Titan 0.15
  (answerable queries scored at least 0.237), bge-small 0.6.

## No-match floor sweep (`python -m evals.min_score_sweep`)

| Embedder | lowest answerable top-hit cosine | highest no-match top-hit cosine | floor |
|---|---:|---:|---:|
| bedrock_titan (1024) | 0.237 | 0.098 | 0.15 (set in `ai/rag.py`) |
| fastembed bge-small | 0.562 | 0.547 | 0.6 (unchanged; note that with the larger query set the gap is only 0.015, and 0.6 sits above the lowest answerable score) |

Queries: 10 retrieval queries and the answerable `search_postings` questions vs the no-match question q11 plus 8 synthetic
off-topic queries. The Titan gap is wide; bge-small's is thin and worth revisiting (X06 reached 0.6 on two points).
