# PR1 — Skill Taxonomy and Eligibility Gates

**Author:** Lili
**Branch:** `feat/ml-taxonomy-gates`
**Implementation commit:** `b6c0e03`
**Date:** 2026-12-06
**Status:** Implementation and local evaluation completed

## 1. Objective

Improve the reliability, coverage and explainability of the job
matching pipeline by expanding the skill taxonomy, standardizing
education and professional licence qualifications, and improving
eligibility gate decisions.

The implementation remains deterministic and does not require
an external LLM, GPU or API key.

## 2. Implementation

### 2.1 Skill Taxonomy

\- Expanded the taxonomy from 71 to 300 canonical skills.
\- Added aliases across 11 professional categories.
\- Achieved 684 unique searchable terms.
\- Implemented case and whitespace normalization.
\- Preserved technical identifiers such as C++, C#, .NET and R.
\- Improved boundary-aware skill extraction.
\- Added alias collision detection.
\- Resolved overlapping aliases.

### 2.2 Qualification Normalization

Introduced `ml/qualifications.py` to centralize education and
professional licence normalization.

Education normalization supports common degree abbreviations
and equivalent naming conventions.

Licence normalization supports professional qualifications,
including P.Eng., CPA, EIT, nursing registrations, legal licences
and trade certifications.

All 13 distinct professional licence requirements found in the
synthetic posting fixtures are recognized.

Licence normalization does not establish legal validity,
professional standing or jurisdictional eligibility.

### 2.3 Eligibility Gates

Improved the following eligibility gates:

\- Location
\- Work mode
\- Education
\- Professional licences
\- Language
\- Work authorization

The implementation distinguishes confirmed incompatibility
from missing or ambiguous information.

Key behaviors:

\- Explicit Canada-wide remote jobs can pass the location gate.
\- Equivalent experience alternatives do not automatically
&#x20; trigger an education failure.
\- Preferred languages are not treated as mandatory requirements.
\- Missing licence evidence produces UNKNOWN rather than an
&#x20; unsupported FAIL decision.
\- Ambiguous work authorization requirements produce UNKNOWN.
\- Posting evidence is preserved when available.
\- Missing evidence quotes are not fabricated.

The existing posting status and publication window behavior
was retained and covered by additional regression tests.

Overall eligibility follows the existing precedence:

FAIL > UNKNOWN > PASS

## 3. Automated Testing

| Test suite | Passing tests |
|---|---:|
| Taxonomy | 41 |
| Qualifications | 84 |
| Eligibility gates | 175 |
| New tests | 300 |
| Existing tests | 73 |
| Full regression suite | 373 |

Ruff validation passed.

Additional checks:

| Validation | Result |
|---|---:|
| Canonical skills | 300 |
| Unique searchable terms | 684 |
| Alias collisions | 0 |
| Recognized fixture licence requirements | 13/13 |

## 4. Evaluation Methodology

The existing synthetic matching dataset was used for both
baseline and post-implementation evaluations.

\- Dataset: `labels_sample.csv`
\- Dataset hash: `efa7421b966395fe`
\- Matching evaluation samples: 64
\- Relevant pairs used for gate evaluation: 15
\- X01 baseline scorer: `dense_cosine`
\- X01 primary metric: `ndcg_at_10`
\- Local evaluation configuration: fake provider

No new scorer weights or feed thresholds were introduced
as part of this PR.

## 5. Before and After Results

| Metric | Before | After | Delta |
|---|---:|---:|---:|
| Weighted Precision@5 | 1.0000 | 1.0000 | 0.0000 |
| Weighted Precision@10 | 0.6000 | 0.6000 | 0.0000 |
| Weighted nDCG@10 | 0.9053 | 0.9053 | 0.0000 |
| Weighted MRR | 1.0000 | 1.0000 | 0.0000 |
| Weighted PR-AUC | 0.9477 | 0.9601 | +0.0124 |
| Dense cosine nDCG@10 | 0.8690 | 0.8676 | -0.0014 |
| MaxSim nDCG@10 | 0.8889 | 0.8615 | -0.0274 |
| MaxSim Precision@10 | 0.6000 | 0.5500 | -0.0500 |
| Strong precision | 0.7143 | 0.7143 | 0.0000 |
| Strong recall | 1.0000 | 1.0000 | 0.0000 |
| Shown precision | 1.0000 | 1.0000 | 0.0000 |
| Shown recall | 0.6667 | 0.6667 | 0.0000 |
| Overall false exclusion rate | 0.2000 | 0.2000 | 0.0000 |

Weighted PR-AUC increased by 1.24 percentage points,
while its ranking metrics and feed decisions remained stable.

MaxSim experienced a decrease in ranking performance.
The cause has not been isolated.

## 6. X01 Scorer Comparison

| Scorer | P@5 | P@10 | nDCG@10 | MRR | PR-AUC |
|---|---:|---:|---:|---:|---:|
| Skill coverage | 0.800 | 0.550 | 0.8615 | 1.000 | 0.8463 |
| Jaccard | 1.000 | 0.600 | 0.9017 | 1.000 | 0.9003 |
| TF-IDF cosine | 1.000 | 0.600 | 0.9005 | 1.000 | 0.9301 |
| BM25 | 1.000 | 0.600 | 0.9005 | 1.000 | 0.9263 |
| Dense cosine | 0.900 | 0.550 | 0.8676 | 1.000 | 0.8895 |
| MaxSim | 0.800 | 0.550 | 0.8615 | 1.000 | 0.8676 |
| Hybrid RRF | 0.900 | 0.550 | 0.8716 | 1.000 | 0.9207 |
| Weighted | 1.000 | 0.600 | 0.9053 | 1.000 | 0.9601 |

Weighted achieved the highest nDCG@10 and PR-AUC
among the evaluated scorers.

Compared with dense cosine, Weighted achieved:

\- Precision@5 improvement: +0.1000
\- Precision@10 improvement: +0.0500
\- nDCG@10 improvement: +0.0377
\- PR-AUC improvement: +0.0706

These results support retaining Weighted as the active
Phase 1 scorer on the current benchmark.

## 7. False Exclusion Analysis

| Profession | Before | After |
|---|---:|---:|
| Accounting | 0.00% | 0.00% |
| Architecture | 0.00% | 0.00% |
| Data | 33.33% | 33.33% |
| Insurance | 0.00% | 0.00% |
| Legal | 0.00% | 0.00% |
| Mechanical | 50.00% | 50.00% |
| Software | 0.00% | 0.00% |
| Trades | 0.00% | 0.00% |
| Overall | 20.00% | 20.00% |

The overall false exclusion rate remains unchanged:
3 of 15 relevant pairs were blocked by a FAIL gate.

Data and Mechanical remain priority areas for future
error analysis.

The expanded regression suite demonstrates expected behavior
for tested edge cases but does not establish a reduction
in false exclusions on the current benchmark.

## 8. Limitations and Follow-up Work

\- The evaluation dataset is small and synthetic.
\- Results do not establish generalization to real candidates.
\- False exclusion rates remain unchanged.
\- False inclusion rates were not measured in this evaluation.
\- MaxSim ranking performance decreased.
\- Qualification aliases are not an exhaustive representation
&#x20; of all Canadian professional qualifications.
\- Remote location recognition uses conservative text patterns
&#x20; and may require additional geographic restriction handling.
\- Language proficiency uses the existing internal level scale,
&#x20; not an official language certification framework.
\- Ambiguous work authorization and security clearance
&#x20; requirements require additional confirmation.
\- Agent latency varied across local executions. No causal
&#x20; relationship with this PR has been established.

Human-labelled evaluation data and threshold calibration
will be addressed in subsequent PRs.

## 9. Reproducibility

### Baseline

\- Git SHA: `4c30160`
\- X01 run: `20261205T160059-48c92b-X01`
\- Full evaluation: `20261205T160546-8f031b`

### Post-implementation

\- Git SHA: `b6c0e03`
\- X01 run: `20261206T152037-3e6b63-X01`
\- Full evaluation: `20261206T152112-2aaebb`

Both post-implementation runs produced identical matching
metrics and used the same dataset hash as the baseline.

Intermediate evaluations executed before the implementation
commit are retained in the append-only evaluation history.

### Commands

```bash
python scripts/dev.py test
python scripts/dev.py exp --id X01
python scripts/dev.py eval
```

### Evidence

\- `evals/history/runs.jsonl`
\- `evals/reports/X01.md`
\- `tests/unit/test_taxonomy.py`
\- `tests/unit/test_qualifications.py`
\- `tests/unit/test_gates.py`
\- `AI_USE.md`

## 10. Conclusion

PR1 expands taxonomy coverage, standardizes qualification
recognition and strengthens deterministic eligibility
gate behavior.

The implementation passed 373 automated tests and recognized
all professional licence requirements present in the
synthetic posting fixtures.

Weighted remains the strongest evaluated scorer, with
improved PR-AUC and stable ranking metrics.

Further human-labelled evaluation and error analysis are
required to establish improvements in false exclusion,
false inclusion and real-world matching quality.
