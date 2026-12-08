# Labels

`labels_sample.csv` has 76 synthetic (user, posting) pairs: Ana and Ben against every fixture
posting except the two exact duplicates. They exist to exercise the evaluation and training
code. **Replace them with blind labels from the team before reporting any metric.**

Columns: `user` (ana/ben), `posting_source_id` (fx-001...), `profession`, `label`, `labeller`.

## Running the matching suite on the team's labels

The 50 annotation profiles (`users.jsonl`, `facts.jsonl` here) load through `ml/fixture_views.profile_view`
next to Ana and Ben, so the suite can score every pair in `pairs_unlabelled.csv`.

1. Put the adjudicated labels in one CSV with at least `user`, `posting_source_id` and `label` (`strong`,
   `possible` or `not`), **one row per pair**: the suite refuses a pair labelled twice, so resolve the
   double-annotated pairs first. Labels come from people only, never from a scorer or an LLM.
   A file saved by Excel ("CSV UTF-8", with a byte-order mark) or Google Sheets reads as is; labels are
   compared trimmed and in lower case (" Strong " is `strong`).
2. Run on everything, or on one side of the posting split:

   ```bash
   MATCHING_LABELS=data/labels/<file>.csv python scripts/dev.py eval --suite matching
   MATCHING_LABELS=data/labels/<file>.csv MATCHING_SPLIT=dev  python scripts/dev.py eval --suite matching
   MATCHING_LABELS=data/labels/<file>.csv MATCHING_SPLIT=test python scripts/dev.py eval --suite matching
   ```

   The dataset column in the history reads `<file>.csv:dev` or `<file>.csv:test`.
3. The split is by posting (`evals/suites/matching.py:posting_halves`): within each profession the fixture
   postings, ordered by a hash of their id, alternate dev, test, dev... It is fixed, a posting is never on both
   sides, and every profession with more than one posting has postings on both sides. On `pairs_unlabelled.csv`
   it gives 216 dev and 184 test pairs. Tune thresholds and weights on dev only; run test once at the end.
4. The suite scores active postings only, like the feed: the 60 pairs on the 5 closed postings (fx-004, fx-012,
   fx-024, fx-028, fx-032) are left out, so `n` is at most 340.

## Original rubric (superseded)

This initial rubric is retained for historical reference.

The Human Annotation Rubric — Phase 1 below was used for the team's blind annotation process.

| Label    | When                                                                                                                                                                                                        |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| strong   | Same profession, at least two thirds of the must-have skills, and no required licence or language is missing. Location and work mode fit the person's hard constraints.                                     |
| possible | Adjacent profession, or one third to two thirds of the must-have skills, and nothing required is clearly missing. Also: a good skill fit with an open question (clearance, licence the CV doesn't mention). |
| not      | Different profession, under one third of the must-have skills, a required licence/language/degree is missing, or the job is outside the person's hard location constraint.                                  |

## Phase 1 — Human-labelled evaluation dataset

### Dataset design

The final dataset contains 400 unique candidate-job pairs generated from 50 synthetic candidate profiles across 10 professional domains.

Each candidate is paired with eight job postings using four sampling categories:

- Same profession: 100 pairs.
- Related profession: 100 pairs.
- Challenging matches: 100 pairs.
- Unrelated profession: 100 pairs.

Pair generation and annotation assignment use deterministic random seeds to support reproducibility.

### Annotation methodology

Five team members independently evaluated the candidate-job pairs using the shared annotation rubric.

- 400 unique candidate-job pairs.
- 320 single-annotated pairs.
- 80 double-annotated pairs.
- 480 original annotation decisions.
- 96 annotations per team member.
- Six additional adjudication decisions.

Annotation sheets excluded model predictions, matching scores, sampling categories, and other annotators' decisions.

### Inter-annotator agreement

Agreement was calculated on the 80 double-annotated pairs before adjudication.

| Metric                 | Result |
| ---------------------- | -----: |
| Double-annotated pairs |     80 |
| Agreements             |     74 |
| Disagreements          |      6 |
| Raw agreement          | 92.50% |
| Pooled Cohen's kappa   | 0.6542 |

The pooled kappa compares primary and secondary annotation roles across multiple annotator combinations rather than a single fixed pair of annotators.

### Disagreement resolution

An additional reviewer independently evaluated the six disputed pairs without access to the original labels or justifications.

All six disagreements were resolved through independent third-party adjudication. The adjudicator's label is the final relevance label, rather than an additional vote in a majority-voting procedure.

For `pair_009`, the original annotators assigned `strong` and `not`. The independent adjudicator assigned `possible`, reflecting relevant professional experience and unresolved qualification requirements, including the requested bachelor's degree and basic QuickBooks proficiency.

The adjudication methodology and the final label for `pair_009` were confirmed by Alejandro in GitHub issue #88. No original annotation decisions were modified.

### Consolidated label distribution

| Label    | Count | Percentage |
| -------- | ----: | ---------: |
| Strong   |    25 |      6.25% |
| Possible |    38 |      9.50% |
| Not      |   337 |     84.25% |
| Total    |   400 |       100% |

The dataset is imbalanced. A majority-class classifier would achieve 84.25% accuracy without identifying any relevant matches. Evaluation should therefore emphasize macro F1, per-class precision and recall, PR-AUC, and confusion matrices rather than accuracy alone.

### Reproducibility

The consolidation pipeline supports two sources:

- Original annotation sheets, including input-content integrity validation.
- Compact annotation evidence containing the 486 individual decisions.

Both sources produce byte-identical consolidated datasets.

To reconstruct the dataset from compact evidence:

```bash
python data/labels/consolidate_annotations.py --source compact --output labels_human_rebuilt.csv
```

Dataset SHA256 (UTF-8, LF line endings):

`2DF783A4656211DB4C32940F9E563C6E4952CA50C7828F315196CAE0F07CBCC5`

CSV generation explicitly uses LF line endings to ensure consistent output across operating systems.

The annotation consolidation pipeline is covered by 31 automated tests, including an end-to-end byte-identical reconstruction test.

### Intended use and limitations

The human-labelled dataset is intended for Phase 1 evaluation. No supervised model is trained on these labels.

Deterministic parameter calibration is permitted using the posting-disjoint development split, as specified in `docs/briefs/lili-pending.md`.

Thresholds and weights must be selected using the development split only. The held-out test split is evaluated after the calibration configuration has been frozen.

The human-labelled dataset is not used to train the learned ranker.

### Development and held-out test split

The human-labelled dataset uses the deterministic posting-disjoint split implemented in PR #97. Postings are assigned to development and test partitions within each profession using a stable hash of their source IDs.

| Partition | Total pairs | Unique postings | Active pairs | Excluded pairs |
|---|---:|---:|---:|---:|
| Development | 216 | 21 | 189 | 27 |
| Test | 184 | 16 | 151 | 33 |
| Total | 400 | 37 | 340 | 60 |

No posting source IDs overlap between the development and test partitions. Closed postings are excluded from matching evaluation.

Proficiency weights and skill floors are calibrated exclusively on the development partition. The held-out test partition is evaluated only after the final configuration has been frozen.

The dataset uses synthetic candidate profiles and job postings. Its results should not be interpreted as proof of generalization to real-world recruitment populations.

Most pairs were evaluated by a single annotator, and the agreement statistics apply only to the double-annotated subset.

The sample labels in `labels_sample.csv` have been used for both training and evaluation. Learned-ranker metrics on those sample labels may therefore be optimistic and should not be presented as held-out performance.

## Human Annotation Rubric — Phase 1

### Objective

Evaluate how well a candidate's documented qualifications and preferences align with a job posting. The label represents professional fit, not the probability of being hired.

### Dataset

- 50 synthetic candidate profiles.
- 10 professional categories.
- 37 non-duplicate job postings.
- 400 unique candidate-posting pairs.
- Eight postings per candidate.

### Labels

| Label        | Definition                                                                                                                                                                              |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `strong`   | Relevant professional background or clearly transferable experience, evidence for at least two-thirds of the required skills, and no unresolved or contradicted mandatory requirements. |
| `possible` | Partial skill alignment, adjacent professional experience, transferable skills, or relevant qualifications with important requirements that need confirmation.                          |
| `not`      | Insufficient relevant skills, no meaningful professional alignment, or a clearly unmet mandatory requirement.                                                                           |

### Annotation rules

1. Evaluate only the information provided in the candidate profile and job posting.
2. Distinguish mandatory requirements from preferred qualifications.
3. Do not treat missing information as confirmed failure.
4. Consider transferable skills and relevant experience when evaluating career changers.
5. Treat basic skill proficiency as partial evidence rather than advanced proficiency.
6. Consider equivalent experience when explicitly accepted by the employer.
7. A preferred language is not a mandatory requirement.
8. Respect explicitly stated hard location and work-mode constraints.
9. Ignore posting lifecycle status and expiration dates when evaluating professional fit.
10. Do not use model scores, automated recommendations, LLMs, or other annotators' answers to assign labels.

### Decision examples

| Scenario                                                                                  | Suggested label   |
| ----------------------------------------------------------------------------------------- | ----------------- |
| Relevant experience, sufficient required skills and confirmed mandatory qualifications    | `strong`        |
| Relevant skills but mandatory professional licence not documented                         | `possible`      |
| Candidate explicitly lacks a mandatory professional licence                               | `not`           |
| Career changer with sufficient transferable skills and confirmed mandatory qualifications | `strong`        |
| Candidate has some relevant skills but requires additional training                       | `possible`      |
| Candidate has no meaningful relevant or transferable qualifications                       | `not`           |
| Candidate meets mandatory requirements but lacks a preferred language                     | Evaluate normally |
| Candidate cannot satisfy a mandatory location constraint                                  | `not`           |

### Annotation procedure

Review the candidate's CV, preferences, job description and requirements.

Assign exactly one label: `strong`, `possible`, or `not`.

Provide a short justification based on the available evidence.

Annotate independently without access to model scores, sampling categories or other annotators' labels.

### Inter-annotator agreement

Selected pairs will be independently evaluated by two annotators. Cohen's kappa will be calculated before adjudication.

Disagreements will be reviewed using the same rubric, and the final adjudicated label will be stored separately from the original annotations.

### Limitations

The profiles and postings are synthetic. The dataset evaluates matching behavior under controlled scenarios and does not represent the full Canadian labour market.

The labels represent evidence-based professional fit, not employer decisions or actual hiring outcomes.
