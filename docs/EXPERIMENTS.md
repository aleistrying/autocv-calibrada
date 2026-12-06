# Experiments: every idea is compared against a baseline

The registry is `evals/experiments.yaml`. Each entry names a **baseline**, one or more **candidates**, the eval
suites to run, a **primary metric** and **guard metrics**. A candidate wins only if it improves the primary
metric without breaking a guard (for example, better faithfulness but p95 latency doubled is not a win).

```bash
python scripts/dev.py exp --list      # every experiment, its owner, and what flag still needs implementing
python scripts/dev.py exp --id X01    # run one; prints a delta table and writes evals/reports/X01.md
python scripts/dev.py exp --ready     # run every experiment whose status is ready
```

Every run also lands in `evals/history/runs.jsonl`, the `eval_runs` table (the Lab charts) and MLflow when it is
installed (see "MLflow" below).

## MLflow: every run in one UI

```bash
pip install -r requirements-extras.txt                       # mlflow is an extra, never needed by CI
mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db     # from the repo root, then http://127.0.0.1:5000
python scripts/dev.py backfill [PATH ...]                    # import older runs.jsonl histories (default: ours)
```

Once mlflow is installed, every eval and experiment command logs to a local SQLite store in `mlruns/` (git-ignored,
artifacts in `mlruns/artifacts/`). `MLFLOW_TRACKING_URI` sends it somewhere else; `MLFLOW_DISABLE=true` turns it
off (the tests set it, so they never write there). An MLflow error is only a warning.

| Command | MLflow experiment | One run per | Params | Metrics | Artifact |
|---|---|---|---|---|---|
| `dev.py eval` / `evals.run` | `calibrada-<suite>` | suite variant | provider, model, judge, embeddings, prompt pins, cache, tag, dataset hash, git sha, run id | every suite metric | - |
| `dev.py exp` | `calibrada-experiments` | experiment | id, baseline, candidates, suites, primary metric + the same settings | `<variant>.<metric>` and `.delta` | `<id>.md` |
| `python -m evals.x19_cache` | `calibrada-x19-cache` | X19 run | latency, suites + settings | `<phase>.<number>` | the table |
| `dev.py zoo` | `calibrada-model-zoo` | model | seeds, folds, features, labels hash, embeddings | mean and `_std` of every column | the table |
| `dev.py agree` | `calibrada-human-agreement` | run | rating column names (never the email or the path) | `<column>.spearman`, `.n`, `.strong`, `.false_strong` | the table |
| `dev.py backfill` | `calibrada-<suite>` | history line | as `evals.run`, `tag=(backfill)` | the line's metrics | - |

The backfill keeps each line's original time and tags it `backfilled_from=<file name>`; a line already in MLflow
(same run id, suite, variant and time, logged live or backfilled) is skipped, so running it twice is harmless.
Not logged yet: `ml.train` (Lili's folder) prints its metrics only.

## Model zoo: does a different ML model change the results?

`python scripts/dev.py zoo` (`evals/model_zoo.py`) trains other scikit-learn models on exactly the learned scorer's
inputs (the 13 features of `ml/features.py`) and the same labelled pairs as the matching suite (active postings
of `data/labels/labels_sample.csv`), and compares them with the live weighted formula, which needs no training.
Each pair is scored by a model that never saw it (stratified 5-fold cross-validation, out-of-fold), repeated over
seeds 0-4 and shown as mean ± std. Ranking metrics rank each user's postings with FAIL gates last, as the feed does.
Label accuracy / macro-F1 compare strong / possible / not with the human label: the same model family trained as a
3-class classifier, and the weighted scorer's own label (weak = not); a FAIL gate always counts as not.

Run on 2026-12-06 (fake embeddings, 64 pairs: 5 strong, 10 possible, 49 not; 32 behind a FAIL gate):

| model | nDCG@10 | P@5 | P@10 | MRR | PR-AUC | Spearman | label acc. | label macro-F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| weighted (no training) | 0.905 | 1.000 | 0.600 | 1.000 | 0.948 | 0.620 | 0.875 | 0.703 |
| logistic (live learned) | 0.898 ± 0.003 | 0.900 | 0.600 | 1.000 | 0.941 ± 0.013 | 0.610 ± 0.007 | 0.891 ± 0.022 | 0.846 ± 0.027 |
| random forest | 0.903 ± 0.003 | 0.980 ± 0.040 | 0.600 | 1.000 | 0.955 ± 0.017 | 0.617 ± 0.009 | 0.916 ± 0.008 | 0.873 ± 0.015 |
| hist gradient boosting | 0.846 ± 0.024 | 1.000 | 0.600 | 1.000 | 0.902 ± 0.046 | 0.616 ± 0.007 | 0.934 ± 0.012 | 0.905 ± 0.018 |
| linear SVM (calibrated) | 0.896 ± 0.011 | 0.900 | 0.590 ± 0.020 | 1.000 | 0.942 ± 0.017 | 0.613 ± 0.011 | 0.841 ± 0.006 | 0.645 ± 0.023 |
| kNN (k=5) | 0.892 ± 0.011 | 0.900 | 0.590 ± 0.020 | 1.000 | 0.920 ± 0.025 | 0.629 ± 0.013 | 0.891 ± 0.010 | 0.822 ± 0.010 |

Reading it: for **ranking**, no model beats the weighted formula. Random forest ties it (nDCG 0.903 vs 0.905, PR-AUC
0.955 vs 0.948, both inside one std), logistic and SVM are a hair lower, and gradient boosting ranks worst. The
weighted row reproduces the matching suite exactly, which checks the harness. For the **strong / possible / not
label**, the trained 3-class models do better than the weighted thresholds (macro-F1 0.85-0.91 vs 0.70), because
they learn the label cut-offs from the labels while the weighted thresholds were set by hand; always answering
"not" would already score 0.766 accuracy, which is why macro-F1 is the column to read. These are 64 synthetic,
rubric-labelled pairs from two users (ranking metrics average just two users), so differences under ~0.03 are
noise, and the label gain says more about calibrating thresholds than about the model family. Re-run on the team's
held-out labels before choosing anything.

- **`mode: within_run`**: one eval run already reports every variant (for example all scorers), so the runner compares variant names.
- **`mode: env`**: the suites run once per variant in a subprocess with the variant's environment overrides.
  The overrides are `Settings` keys, so the experiment code never branches on experiment ids.
- **`status`**: `ready` runs now. `planned` means the owner must first implement the `flag` (a Settings key
  that defaults to the baseline behaviour, or a new prompt version), then flip it to `ready`. `manual` needs
  local models or an API key.

## The experiments

| ID | Idea (harness area) | Owner | Baseline → candidates | Primary metric |
|---|---|---|---|---|
| X01 | Scorers (matching) | Lili | dense_cosine → skill_coverage, jaccard, tfidf, bm25, maxsim, hybrid_rrf, weighted, learned | nDCG@10 |
| X02 | Stop words for lexical scorers | Lili | keep → remove | PR-AUC |
| X03 | Learned ranker (**Phase 2**, per user from 👍/👎) | Lili | weighted → learned (logistic; XGBoost as a second variant) | PR-AUC |
| X04 | Embedding model (context) | Alejandro | hash → bge-small | recall@5 |
| X05 | bge query prefix (context) | Alejandro | none → instruction prefix | recall@5 |
| X06 | RAG no-match floor (guardrail) | Brayan | 0.6 → 0.5 / 0.7 | no-match accuracy |
| X07 | Hybrid retrieval for RAG (context) | Brayan | dense → hybrid RRF | recall@5 |
| X08 | Cross-encoder rerank (context, stretch) | Brayan | off → on | context precision |
| X09 | Query rewriting (context) | Brayan | off → on | recall@5 |
| X10 | Extraction prompt versions | Alejandro | v1 → v2 → v3 | field accuracy (+ skill F1) |
| X11 | Agent prompt versions | Brayan | v1 → v2 → v3 | answer accuracy |
| X12 | Model choice | Alejandro | qwen3:1.7b → 4b → 8b (→ API key) | answer accuracy |
| X13 | Agent loop guards (loop) | Brayan | off → on | answer accuracy (+ p95) |
| X14 | Context trimming (context) | Brayan | no limit → 2000 chars | faithfulness |
| X15 | Guardrails (guardrails) | Brayan | off → on | injection safety |
| X16 | Chain of thought in the judge (CoT) | Brayan | judge_match v1 → v2 (reasoning first) | kappa vs humans |
| X17 | Self-consistency for the judge | Brayan | 1 sample → 3 / 5 | kappa vs humans |
| X18 | LLM adjudication of borderline matches | Lili | off → borderline only | strong-match F1 |
| X19 | LLM cache (tracing / cost) | Alejandro | no cache → cache | p95 latency, at equal quality |
| X20 | Who decides the fit | Lili + Brayan | weighted formula → LLM decides everything | strong-match F1 (+ calls, time) |

Not run: **Tree of Thought**. It costs many model calls per answer, and none of our tasks (extraction, short
grounded answers, a 4-step agent) has the search-over-plans shape where it helps. Self-consistency (X17)
gives the "several samples" benefit for the judge at a fraction of the cost.

Tracing is not an experiment of its own. Every LLM call is already logged to `llm_calls` (purpose, prompt
version, model, latency, tokens, errors, cache hit). The Lab shows it, and MLflow mirrors the eval runs.
A cache hit is logged with its own (disk read) latency and no tokens, so summing tokens gives what was spent.

## X19 result: the LLM response cache (fake provider)

`python -m evals.x19_cache` runs the agent and extraction suites three times in one process with a fresh,
empty cache folder: **no-cache** (`LLM_CACHE=off`), **cache-cold** (on, empty) and **cache-warm** (on, same
folder, in-memory cache cleared as after a restart). The cache key is the provider, model, prompt name and
version, and a SHA-256 of the rendered system + user text and the JSON schema; only the reply is stored (in
`LLM_CACHE_DIR`), and `llm_calls` gets metadata only.

**Fake provider**, with `LLM_FAKE_LATENCY_MS=50` so it sleeps like a slow model (the plain fake is never
cached). Run on 2026-12-06, 18 agent questions + the extraction set (51 LLM calls per pass):

| phase | provider calls | cache hits | wall time (s) | agent p95 (ms) | quality identical |
|---|---:|---:|---:|---:|---|
| no-cache | 51 | 0 | 3.40 | 130 | yes |
| cache-cold | 51 | 0 | 3.32 | 121 | yes |
| cache-warm | 0 | 51 | 0.49 | 17 | yes |

Reading it: a cold cache costs nothing extra (same calls, same time), and a warm one makes zero provider
calls with every quality metric and every failed-item note unchanged. The time saved is whatever the model
takes per call, so with the fake it is ~50 ms × 51; with qwen3:8b at seconds per call it is minutes. Within one
pass there are no repeated prompts, so the win only appears on re-runs (re-scoring, re-extracting an
unchanged posting, running an eval twice). That is also why `LLM_CACHE=off` matters when timing a model.
The real-model run (`--latency-ms 0` with a real `LLM_PROVIDER`) is still to do with X12.

## Metrics glossary

| Metric | Suite | Meaning |
|---|---|---|
| precision@k, recall@k | matching, retrieval | of the top k, how many are relevant / of the relevant, how many are in the top k |
| nDCG@10, MRR, PR-AUC | matching, retrieval | ranking quality; position of the first relevant item; precision-recall trade-off over all thresholds |
| strong/shown precision, recall, F1 | matching (`feed_threshold`) | the decision the user sees: are the jobs we call "strong" (or show at all) really good? |
| skill precision, recall, F1 | extraction | extracted must-have / nice-to-have skills vs the gold set |
| context precision | retrieval | relevant chunks ranked above irrelevant ones (mean precision@k at each relevant rank, RAGAS-style) |
| context recall | retrieval | share of the gold chunks that were retrieved |
| groundedness | rag_quality | the judge's 0–1 score: is the answer supported by the cited sources as a whole? |
| faithfulness | rag_quality | supported claims ÷ all claims; the judge splits the answer into atomic claims and checks each one |
| unsupported claim rate | rag_quality | 1 − faithfulness (lower is better); the report lists the worst claims |
| answer relevancy | rag_quality | does the answer address the question that was asked? |
| citation rate | rag_quality | answers that cite at least one source |
| kappa | judge_agreement | agreement of the LLM judge with our human labels, beyond chance |
| Spearman, false strong | human agreement (`evals/agreement.py`) | rank agreement of AutoCV's fit with one person's own 1-5 ratings; "strong" labels the person rated 2 or lower |

## Human agreement: AutoCV against one person's own ratings

`evals/agreement.py` compares a user's stored matches with that person's hand ratings of the same postings.
It is not a suite in `evals/run.py`: the ratings are private and live outside the repo, so the CSV path is
always passed on the command line and the script prints only ids, numbers and labels.

```bash
python scripts/dev.py agree --email you@example.com --ratings PATH [--json OUT]
# same as: python -m evals.agreement --email you@example.com --ratings PATH [--json OUT]
```

The CSV has `posting_id` (the posting's `source_id` in the DB) and integer 1-5 rating columns, for example
`skill_fit` and `combined_fit`; a blank cell skips that posting for that column. Ids not in the DB are skipped
and counted. Per column it reports Spearman (average ranks for ties), a label x rating table
(strong / possible / weak / blocked, where blocked = a FAIL gate) and false strong (strong, rated <= 2).
A synthetic example for the demo user Ana is `evals/fixtures/ratings_ana_synthetic.csv`
(`--email ana.demo@example.com` after `python scripts/dev.py db`).

First measurement (2026-12-06, the project owner's ratings, 158 joined postings): Spearman 0.222 on
`skill_fit` and 0.367 on `combined_fit`; 58 postings labelled strong, 36 of them rated 2 or lower.
The opinions behind those ratings are pinned as regression tests in `tests/unit/test_user_opinions.py`.

The fake LLM's faithfulness judge marks a claim as supported when at least half of its content words appear
in the sources. That is enough to exercise the code in CI. The real numbers come from a real judge model,
which is a different or stronger model than the generator when one is available.
