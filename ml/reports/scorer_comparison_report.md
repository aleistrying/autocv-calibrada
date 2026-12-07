# PR3 — Scorer Correctness and Ranking Comparison

**Author:** Lili Perez Clavijo  

**Date:** December 7, 2026  

**Experiment:** X01 — Which scorer ranks jobs best?  

**Branch:** `feat/ml-scorer-comparison`

## 1. Objective

Improve the correctness, robustness, and consistency of the matching scorers while preserving the existing weighted scoring strategy, eligibility gates, and classification thresholds.

This PR also evaluates whether the corrections affect ranking performance relative to the previous implementation.

## 2. Implementation Changes

| Component | Previous behavior | Updated behavior |
|---|---|---|
| BM25 | Negative IDF values could produce negative normalized scores. | Non-negative IDF and bounded scores within [0, 1]. |
| Hybrid RRF | Tied scores received different ranks based on input order. | Tied candidates receive average ranks. |
| TF-IDF | The cached profile vector could be reused for a different or updated profile. | Profile-aware cache invalidation. |
| TF-IDF | Empty vocabularies could raise an exception. | Empty or invalid corpora return zero similarity. |
| Profile evidence | Level-zero skills could contribute to textual similarity. | Level-zero skill facts are excluded from scoring text. |
| MaxSim | Level-zero skill embeddings could contribute to similarity. | Level-zero skill facts are excluded from evidence vectors. |
| Similarity metrics | Mathematical equivalence was not explicitly covered by regression tests. | Tests verify cosine, dot product, and Euclidean ranking equivalence under L2 normalization for nonzero normalized vectors. |

No scoring weights, proficiency weights, eligibility rules, or classification thresholds were modified by this PR.

## 3. Experimental Methodology

A controlled before-and-after evaluation was performed using the X01 experiment registry.

| Parameter | Before | After |
|---|---|---|
| Git SHA | `548e023` | `7b3ae0a` |
| Run ID | `20261207T051656-7d5237-X01` | `20261207T051941-d03b62-X01` |
| Dataset | labels\_sample.csv | labels\_sample.csv |
| Dataset hash | efa7421b966395fe | efa7421b966395fe |
| Evaluated pairs | 64 | 64 |
| Embedding provider | fake | fake |
| LLM provider | fake | fake |
| Primary metric | nDCG@10 | nDCG@10 |

Dataset and JSONL fixture hashes were verified before the comparison. Both evaluations used the same environment and the same experiment configuration.

The baseline includes the direction-fit and eligibility changes merged in PR #75.

Reproduction command:

```bash

python scripts/dev.py exp --id X01

```

Both evaluation runs are preserved in `evals/history/runs.jsonl`.

## 4. Ranking Results

### 4.1. Before-and-After Comparison

| Scorer | nDCG@10 Before | nDCG@10 After | Delta | PR-AUC Before | PR-AUC After |
|---|---:|---:|---:|---:|---:|
| Skill Coverage | 0.8615 | 0.8615 | 0.0000 | 0.8796 | 0.8796 |
| Jaccard | 0.9017 | 0.9017 | 0.0000 | 0.9003 | 0.9003 |
| TF-IDF | 0.9005 | 0.9005 | 0.0000 | 0.9301 | 0.9301 |
| BM25 | 0.9005 | 0.9005 | 0.0000 | 0.9263 | 0.9263 |
| Dense Cosine | 0.8676 | 0.8676 | 0.0000 | 0.8895 | 0.8895 |
| MaxSim | 0.8615 | 0.8615 | 0.0000 | 0.8676 | 0.8676 |
| Hybrid RRF | 0.8716 | 0.8954 | +0.0238 | 0.9207 | 0.9222 |
| Weighted | 0.9026 | 0.9026 | 0.0000 | 0.9646 | 0.9646 |

### 4.2. Final Scorer Comparison

| Scorer | Precision@5 | Precision@10 | nDCG@10 | MRR | PR-AUC |
|---|---:|---:|---:|---:|---:|
| Skill Coverage | 0.8000 | 0.5500 | 0.8615 | 1.0000 | 0.8796 |
| Jaccard | 1.0000 | 0.6000 | 0.9017 | 1.0000 | 0.9003 |
| TF-IDF | 1.0000 | 0.6000 | 0.9005 | 1.0000 | 0.9301 |
| BM25 | 1.0000 | 0.6000 | 0.9005 | 1.0000 | 0.9263 |
| Dense Cosine | 0.9000 | 0.5500 | 0.8676 | 1.0000 | 0.8895 |
| MaxSim | 0.8000 | 0.5500 | 0.8615 | 1.0000 | 0.8676 |
| Hybrid RRF | 0.9000 | 0.6000 | 0.8954 | 1.0000 | 0.9222 |
| Weighted | 1.0000 | 0.6000 | 0.9026 | 1.0000 | 0.9646 |

### 4.3. Hybrid RRF Improvement

| Metric | Before | After | Absolute Delta | Relative Improvement |
|---|---:|---:|---:|---:|
| Precision@5 | 0.9000 | 0.9000 | 0.0000 | 0.00% |
| Precision@10 | 0.5500 | 0.6000 | +0.0500 | +9.09% |
| nDCG@10 | 0.8716 | 0.8954 | +0.0238 | +2.73% |
| MRR | 1.0000 | 1.0000 | 0.0000 | 0.00% |
| PR-AUC | 0.9207 | 0.9222 | +0.0015 | +0.16% |

Hybrid RRF improved across three ranking metrics without decreasing Precision@5 or MRR.

The tie-aware ranking implementation is a plausible contributor to this improvement. However, the changes were evaluated together, so individual causal contributions have not been isolated through ablation experiments.

## 5. Comparison Against Dense Cosine

Weighted remains the strongest evaluated scorer on the primary metric, achieving an nDCG@10 of 0.9026 compared with 0.8676 for Dense Cosine.

Weighted also achieves the highest PR-AUC of 0.9646, compared with 0.8895 for Dense Cosine.

The updated Hybrid RRF scorer achieves an nDCG@10 of 0.8954, reducing its performance gap relative to the weighted scorer.

These results support retaining the deterministic weighted scorer as the Phase 1 default under the evaluated conditions.

## 6. Classification and Eligibility Regression Analysis

| Metric | Before | After |
|---|---:|---:|
| Strong Precision | 1.0000 | 1.0000 |
| Strong Recall | 1.0000 | 1.0000 |
| Possible Precision | 1.0000 | 1.0000 |
| Possible Recall | 0.3000 | 0.3000 |
| Shown Precision | 1.0000 | 1.0000 |
| Shown Recall | 0.5333 | 0.5333 |
| Classification Accuracy | 0.8906 | 0.8906 |
| Macro-F1 | 0.7983 | 0.7983 |
| False Exclusion Rate | 0.2000 | 0.2000 |

No regression was observed in the reported classification or eligibility metrics.

### Confusion Matrix

Rows represent ground-truth labels, and columns represent predicted feed labels.

| Actual / Predicted | Strong | Possible | Not |
|---|---:|---:|---:|
| Strong | 5 | 0 | 0 |
| Possible | 0 | 3 | 7 |
| Not | 0 | 0 | 49 |

The confusion matrix remains unchanged.

The low Possible recall indicates that further investigation of eligibility decisions, proficiency weights, and classification thresholds is warranted. Threshold calibration is outside the scope of this PR.

## 7. Regression Testing

The PR introduces 69 regression tests covering:

- BM25 score bounds and edge cases.

- Hybrid RRF tie handling and input-order independence.

- TF-IDF profile cache invalidation and empty vocabulary handling.

- Level-zero skill exclusion from textual and embedding evidence.

- Mathematical equivalence of similarity measures.

Final validation:

| Check | Result |
|---|---|
| New regression tests | 69 passed |
| Full test suite | 1,162 passed, 1 skipped |
| Ruff | All checks passed |
| Git diff validation | No whitespace errors |
| Ranking metric regressions | None observed |

## 8. Limitations

- The evaluation uses 64 synthetic candidate-posting pairs rather than an independent human-labelled test dataset.

- Fake hash-based embeddings do not represent the semantic capabilities of a production embedding model.

- The results are descriptive and do not establish statistical significance.

- The individual effects of the corrections were not isolated through ablation experiments.

- BM25 terms with negative IDF are clipped to zero, which prevents negative contributions but may reduce the influence of frequent terms.

- Some corrected edge cases are not reflected in aggregate ranking metrics.

- The learned scorer was not included in the recorded X01 results.

- Strong precision and recall are based on only five ground-truth Strong pairs.

## 9. Conclusion

This PR improves scorer correctness and robustness while preserving existing matching behavior on the evaluated dataset.

Hybrid RRF demonstrates a 2.73% relative improvement in nDCG@10 and a 9.09% relative improvement in Precision@10.

All other evaluated ranking, classification, and eligibility metrics remain unchanged.

The weighted scorer remains the strongest evaluated approach under the current experimental conditions. Further work should focus on independent human-labelled evaluation, proficiency calibration, and validation with real semantic embeddings.

