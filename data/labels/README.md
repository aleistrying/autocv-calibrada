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

## Rubric (strong / possible / not)

Label the fit of the person to the job **as described**, ignoring whether the posting is still
open (status is a lifecycle gate, not fit).

| Label    | When                                                                                                                                                                                                        |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| strong   | Same profession, at least two thirds of the must-have skills, and no required licence or language is missing. Location and work mode fit the person's hard constraints.                                     |
| possible | Adjacent profession, or one third to two thirds of the must-have skills, and nothing required is clearly missing. Also: a good skill fit with an open question (clearance, licence the CV doesn't mention). |
| not      | Different profession, under one third of the must-have skills, a required licence/language/degree is missing, or the job is outside the person's hard location constraint.                                  |

## How to collect real labels (blind)

Phase 1: 200 pairs, 40 per teammate, 40 of them labelled twice. They are for **evaluation only**
(the answer key for the matching suite and for checking the LLM fit judge). The Phase 1 ranker is the
weighted formula, so nothing is trained on them; the learned ranker is Phase 2, per user, from 👍/👎.

1. Export pairs without any scores: `user, posting_source_id, title, requirements`.
2. Two people label each pair independently with this rubric; disagreements are discussed and
   resolved, and Cohen's kappa between the two is reported.
3. Keep a held-out split that `ml/train.py` never sees (the sample labels are used for both
   training and the matching suite, so `learned` metrics on them are optimistic).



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
