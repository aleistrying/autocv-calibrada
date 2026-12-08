# Human-Labelled Matching Evaluation and Calibration

**Author:** Lili Perez Clavijo

**Date:** December 8, 2026

**Phase:** Phase 1 — Deterministic Matching

**Scope:** Human-labelled evaluation, proficiency calibration, classification thresholds, and error analysis.

## 1. Executive Summary

This experiment evaluates the deterministic matching pipeline using independently annotated candidate–posting pairs.

The primary objective was to achieve Strong precision of at least 80% while maintaining useful recall, without training a learned ranker or using the held-out test set for parameter selection.

The selected configuration improved development-set Strong precision from 69.23% to 90.00%, maintaining Strong recall at 64.29%.

On the held-out test set, the calibrated configuration achieved:

- Strong precision: 85.71%.

- Strong recall: 54.55%.

- Recommendation precision: 94.74%.

- Macro F1: 0.733.

- Weighted PR-AUC: 0.691.

Although the calibrated configuration met the precision target, it did not outperform the original baseline on the held-out test set. Therefore, the development-set improvement should not be interpreted as a demonstrated general improvement.

## 2. Human-Labelled Dataset

The evaluation dataset consists of 50 synthetic candidate profiles across 10 professions and 400 unique candidate–posting pairs.

The sampling strategy includes four categories, with 100 pairs in each:

- Same profession.

- Related profession.

- Challenging matches.

- Unrelated profession.

Five team members independently completed 480 original annotations. Of the 400 unique pairs, 320 received one annotation and 80 received two independent annotations.

### 2.1. Inter-Annotator Agreement

| Metric | Result |

|---|---:|

| Double-annotated pairs | 80 |

| Agreements | 74 |

| Disagreements | 6 |

| Raw agreement | 92.50% |

| Cohen's kappa | 0.6542 |

All six disagreements were resolved through independent third-party adjudication. The adjudicator's decision determined the final relevance label, as confirmed in GitHub issue #88.

No model predictions or automated relevance labels were used to assign the human labels.

### 2.2. Final Label Distribution

| Label | Count | Percentage |

|---|---:|---:|

| Strong | 25 | 6.25% |

| Possible | 38 | 9.50% |

| Not | 337 | 84.25% |

| Total | 400 | 100% |

The dataset is substantially imbalanced. Consequently, accuracy alone is insufficient for evaluating matching quality.

## 3. Evaluation Methodology

### 3.1. Posting-Disjoint Split

The existing deterministic posting-level split was used to prevent the same posting from appearing in both development and test sets.

| Split | Total pairs | Unique postings | Active pairs | Excluded closed pairs |

|---|---:|---:|---:|---:|

| Development | 216 | 21 | 189 | 27 |

| Test | 184 | 16 | 151 | 33 |

| Total | 400 | 37 | 340 | 60 |

There is no posting overlap between the development and test sets.

Closed postings were excluded from matching evaluation because they are not eligible for active recommendations.

The split is posting-disjoint rather than candidate-disjoint. Therefore, the evaluation measures generalization to unseen postings, not necessarily unseen candidate profiles.

### 3.2. Calibration Protocol

The deterministic calibration evaluated 108 configurations exclusively on the development split.

The search space included:

| Parameter | Candidate values |

|---|---|

| Level 2 proficiency weight | 0.75, 0.85, 0.90, 1.00 |

| Strong fit threshold | 0.70, 0.75, 0.80 |

| Strong skill floor | 0.70, 0.75, 0.80 |

| Possible skill floor | 0.1875, 0.20, 0.25 |

The Possible fit threshold remained fixed at 0.45.

Thirty configurations satisfied the minimum Strong precision requirement of 0.80 and had nonzero Strong recall.

Eligible configurations were ranked by Strong recall, macro F1, irrelevant Strong predictions, recommendation recall, and distance from the original parameters.

The selected configuration was frozen before the held-out test evaluation.

## 4. Selected Configuration

| Parameter | Baseline | Calibrated |

|---|---:|---:|

| Level 2 proficiency weight | 0.75 | 0.75 |

| Strong fit threshold | 0.70 | 0.75 |

| Strong skill floor | 0.70 | 0.80 |

| Possible fit threshold | 0.45 | 0.45 |

| Possible skill floor | 0.25 | 0.25 |

The original proficiency weights were retained because increasing them did not provide a sufficient advantage under the selection criteria.

The calibration changed only the Strong fit threshold and Strong skill floor. The category weights, eligibility gates, and underlying ranking algorithms remained unchanged.

## 5. Development Results

| Metric | Baseline | Calibrated |

|---|---:|---:|

| Active pairs | 189 | 189 |

| Strong precision | 0.692 | 0.900 |

| Strong recall | 0.643 | 0.643 |

| Strong F1 | 0.667 | 0.750 |

| Possible precision | 0.400 | 0.538 |

| Possible recall | 0.211 | 0.368 |

| Shown precision | 0.870 | 0.870 |

| Shown recall | 0.606 | 0.606 |

| Accuracy | 0.878 | 0.894 |

| Macro F1 | 0.631 | 0.713 |

| Weighted PR-AUC | 0.727 | 0.727 |

| False exclusion rate | 0.121 | 0.121 |

Strong precision increased by 20.77 percentage points without reducing Strong recall.

Three Possible examples previously classified as Strong were correctly downgraded to Possible. The number of correctly identified Strong examples remained unchanged.

Ranking metrics remained unchanged because the calibration modified classification thresholds rather than the underlying fit scores.

## 6. Held-Out Test Results

The frozen configuration was evaluated on 151 active pairs from postings excluded from development.

A subsequent diagnostic execution reproduced the official test metrics and generated individual predictions. The original baseline was also evaluated retrospectively on the same test pairs for comparison.

No additional parameter selection was performed.

| Metric | Baseline | Calibrated |

|---|---:|---:|

| Strong precision | 0.875 | 0.857 |

| Strong recall | 0.636 | 0.545 |

| Strong F1 | 0.737 | 0.667 |

| Possible precision | 0.727 | 0.667 |

| Possible recall | 0.500 | 0.500 |

| Possible F1 | 0.593 | 0.571 |

| Shown precision | 0.947 | 0.947 |

| Shown recall | 0.667 | 0.667 |

| Shown F1 | 0.783 | 0.783 |

| Accuracy | 0.914 | 0.907 |

| Macro F1 | 0.763 | 0.733 |

| False Strong predictions | 1 | 1 |

The calibrated configuration exceeded the predefined 80% Strong precision target. However, the original baseline achieved higher Strong precision, Strong recall, and macro F1 on the same held-out test pairs.

Both configurations maintained identical recommendation precision and recall.

The calibrated configuration should therefore be considered an experimentally validated candidate configuration rather than a demonstrated improvement over the original baseline.

Final adoption requires team review.

## 7. Scorer Comparison

### 7.1. Development Ranking Metrics

| Scorer | P@5 | P@10 | nDCG@10 | MRR | PR-AUC |

|---|---:|---:|---:|---:|---:|

| Skill coverage | .128 | .066 | .475 | .480 | .651 |

| Jaccard | .128 | .066 | .478 | .480 | .625 |

| TF-IDF cosine | .128 | .066 | .477 | .480 | .700 |

| BM25 | .128 | .066 | .471 | .470 | .478 |

| Dense cosine | .128 | .066 | .477 | .480 | .674 |

| MaxSim | .128 | .066 | .477 | .480 | .648 |

| Hybrid RRF | .128 | .066 | .476 | .480 | .493 |

| Weighted | .128 | .066 | .477 | .480 | .727 |

### 7.2. Held-Out Test Ranking Metrics

| Scorer | P@5 | P@10 | nDCG@10 | MRR | PR-AUC |

|---|---:|---:|---:|---:|---:|

| Skill coverage | .108 | .054 | .439 | .440 | .656 |

| Jaccard | .108 | .054 | .439 | .440 | .652 |

| TF-IDF cosine | .108 | .054 | .439 | .440 | .590 |

| BM25 | .108 | .054 | .432 | .430 | .299 |

| Dense cosine | .108 | .054 | .432 | .430 | .620 |

| MaxSim | .108 | .054 | .439 | .440 | .656 |

| Hybrid RRF | .108 | .054 | .439 | .440 | .344 |

| Weighted | .108 | .054 | .439 | .440 | .691 |

Weighted scoring achieved the highest PR-AUC on both development and test sets, supporting its continued use as the primary deterministic scorer.

However, Weighted did not outperform every alternative on every ranking metric.

Precision@K values should be interpreted in the context of the sparse annotated candidate–posting lists and the evaluator's fixed-K metric definitions.

![Scorer comparison](figures/human_scorer_comparison.png)

## 8. Confusion Matrix and Precision-Recall Analysis

### 8.1. TEST Baseline

Rows represent human labels and columns represent predicted labels.

| Actual / Predicted | Strong | Possible | Not |

|---|---:|---:|---:|

| Strong | 7 | 3 | 1 |

| Possible | 0 | 8 | 8 |

| Not | 1 | 0 | 123 |

### 8.2. TEST Calibrated

| Actual / Predicted | Strong | Possible | Not |

|---|---:|---:|---:|

| Strong | 6 | 4 | 1 |

| Possible | 0 | 8 | 8 |

| Not | 1 | 0 | 123 |

The net effect of calibration on the held-out test set was one additional Strong-to-Possible classification error.

The calibrated configuration correctly classified 137 of 151 pairs, compared with 138 for the baseline.

![Confusion matrices](figures/human_confusion_matrices.png)

### 8.3. Precision-Recall Curve

The diagnostic Precision-Recall curve treats Strong and Possible as relevant and Not as irrelevant.

It uses the raw weighted fit score rather than the complete gate-aware classification decision. Consequently, its Average Precision may differ from the official matching evaluator's PR-AUC.

![Precision-Recall curve](figures/human_precision_recall.png)

## 9. Error Analysis by Profession

| Profession | Pairs | Errors | Error rate | Relevant pairs | False exclusions | FER |

|---|---:|---:|---:|---:|---:|---:|

| Accounting | 21 | 0 | 0.00% | 2 | 0 | 0.00% |

| Architecture | 10 | 3 | 30.00% | 7 | 0 | 0.00% |

| Data | 33 | 0 | 0.00% | 2 | 0 | 0.00% |

| Insurance | 10 | 1 | 10.00% | 2 | 0 | 0.00% |

| Legal | 13 | 3 | 23.08% | 5 | 1 | 20.00% |

| Mechanical | 26 | 2 | 7.69% | 2 | 1 | 50.00% |

| Nursing | 9 | 1 | 11.11% | 3 | 0 | 0.00% |

| Software | 9 | 1 | 11.11% | 1 | 0 | 0.00% |

| Trades | 20 | 3 | 15.00% | 3 | 2 | 66.67% |

| Total | 151 | 14 | 9.27% | 27 | 4 | 14.81% |

The profession grouping in this diagnostic table refers to candidate profession.

Architecture had the highest classification error rate, while Trades had the highest false exclusion rate.

The overall gate false exclusion rate was 14.81%, representing four relevant pairs excluded by eligibility gates.

Cybersecurity had no active pairs in the test split and could not be evaluated independently.

Profession-specific rates should be interpreted cautiously because some professions contain very few relevant examples.

![Profession error rates](figures/human_profession_errors.png)

## 10. Worst False-Positive Analysis

Only two false Strong predictions were observed across the calibrated development and test sets. Both received the maximum fit score of 1.00.

| Split | Pair ID | Candidate | Posting | Human label | Prediction | Fit | Eligibility |

|---|---|---|---|---|---|---:|---|

| DEV | pair_306 | nursing_04 | fx-029 | Not | Strong | 1.00 | UNKNOWN |

| TEST | pair_386 | trades_04 | fx-038 | Not | Strong | 1.00 | UNKNOWN |

### 10.1. Nursing — Development

The candidate demonstrated relevant technical skills, but the required RN registration was not established by the candidate's qualifications.

The human assessment classified the pair as Not, while the system classified it as Strong with UNKNOWN eligibility.

### 10.2. Trades — Held-Out Test

The candidate demonstrated relevant technical skills and held a G2 gas licence, but the posting required a 313A certificate.

The human assessment classified the pair as Not. The system assigned Strong despite unresolved eligibility.

### 10.3. Common Failure Pattern

Both cases indicate a potential gap between technical skill alignment and mandatory professional qualifications.

Neither case reported missing skills or failed gates, despite the unresolved professional requirements.

Increasing classification thresholds alone cannot resolve these particular errors because both candidates received the maximum fit score.

Future work should investigate whether unresolved mandatory licences or registrations should prevent a Strong classification.

This hypothesis must be evaluated using an independent dataset rather than tuning against these two examples, which sit one in each split: pair_306 (RN) in DEV and pair_386 (313A) in the held-out TEST split.

No third false Strong example is reported because only two were observed.

## 11. Limitations

- The candidate profiles are synthetic and may not represent the diversity of real job seekers.

- The dataset is substantially imbalanced toward Not labels.

- Only 11 Strong examples are available in the held-out test set.

- Most pairs received a single human annotation.

- Posting-disjoint evaluation does not establish generalization to unseen candidates.

- Some professions contain very few relevant test examples.

- Cybersecurity has no active test pairs.

- Eligibility gates continue to exclude some relevant opportunities.

- Professional qualification handling remains an important source of classification errors.

- Development-set calibration gains did not consistently generalize to the held-out test set.

- The evaluation does not establish statistically significant superiority over the baseline.

## 12. Reproducibility

### 12.1. Dataset Reconstruction

```bash

python data/labels/consolidate_annotations.py --source compact --output labels_human_rebuilt.csv

```

Final dataset SHA-256:

```text

2DF783A4656211DB4C32940F9E563C6E4952CA50C7828F315196CAE0F07CBCC5

```

### 12.2. Development Calibration

```bash

python -m evals.calibrate_human

```

### 12.3. Official Matching Evaluation

PowerShell:

```powershell

$env:MATCHING_LABELS = "data/labels/labels_human.csv"

$env:MATCHING_SPLIT = "dev"

python scripts/dev.py eval --suite matching

```

For held-out evaluation, use `MATCHING_SPLIT=test` only after freezing the configuration.

Clear the environment variables after evaluation.

```powershell

Remove-Item Env:MATCHING_LABELS

Remove-Item Env:MATCHING_SPLIT

```

### 12.4. Diagnostic Analysis and Figures

```bash

python -m evals.analyze_human

python -m evals.plot_human_results

```

The CSVs go to the git-ignored `var/human-calibration/`; the figures need pandas and matplotlib from
`requirements-extras.txt`, and the scorer comparison reads its PR-AUC values from `evals/history/runs.jsonl`.

The diagnostic analysis uses the frozen configuration and original baseline. It does not perform additional parameter selection.

### 12.5. Evaluation Run IDs

| Evaluation | Run ID |

|---|---|

| DEV baseline | 20261208T054817-96d635 |

| DEV calibrated | 20261208T060937-a01976 |

| TEST baseline | 20261208T161205-f30084 (`feed_threshold` and `feed_classes` only) |

| TEST calibrated | 20261208T061058-6f085e |

In the history the calibrated runs' decision rows are named `feed_threshold:calibrated` and
`feed_classes:calibrated`; the ranking rows (PR-AUC, nDCG and the rest) do not depend on the thresholds, so the
DEV calibrated run keeps only its decision rows and the TEST baseline run adds only its decision rows.

The official evaluation history is retained in `evals/history/runs.jsonl`.

## 13. Conclusion and Recommendations

The human-labelled evaluation provides a more substantial basis for assessing deterministic matching than the original sample dataset.

The calibration achieved the predefined Strong precision target on both development and held-out test sets. However, the original baseline performed better on several held-out classification metrics.

The results support retaining Weighted as the primary deterministic ranking method while treating the calibrated thresholds as a candidate configuration requiring team review.

Future work should prioritize mandatory professional qualification handling, gate false exclusions, larger independently annotated datasets, and candidate-disjoint evaluation.

No parameters were adjusted after inspecting the held-out test results. Learned-ranker training remains outside the scope of this Phase 1 calibration experiment.
