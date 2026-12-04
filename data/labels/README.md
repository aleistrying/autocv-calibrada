# Labels

`labels_sample.csv` has 76 synthetic (user, posting) pairs: Ana and Ben against every fixture
posting except the two exact duplicates. They exist to exercise the evaluation and training
code. **Replace them with blind labels from the team before reporting any metric.**

Columns: `user` (ana/ben), `posting_source_id` (fx-001...), `profession`, `label`, `labeller`.

## Rubric (strong / possible / not)

Label the fit of the person to the job **as described**, ignoring whether the posting is still
open (status is a lifecycle gate, not fit).

| Label | When |
|---|---|
| strong | Same profession, at least two thirds of the must-have skills, and no required licence or language is missing. Location and work mode fit the person's hard constraints. |
| possible | Adjacent profession, or one third to two thirds of the must-have skills, and nothing required is clearly missing. Also: a good skill fit with an open question (clearance, licence the CV doesn't mention). |
| not | Different profession, under one third of the must-have skills, a required licence/language/degree is missing, or the job is outside the person's hard location constraint. |

## How to collect real labels (blind)

Phase 1: 200 pairs, 40 per teammate, 40 of them labelled twice. They are for **evaluation only**
(the answer key for the matching suite and for checking the LLM fit judge). The Phase 1 ranker is the
weighted formula, so nothing is trained on them; the learned ranker is Phase 2, per user, from 👍/👎.

1. Export pairs without any scores: `user, posting_source_id, title, requirements`.
2. Two people label each pair independently with this rubric; disagreements are discussed and
   resolved, and Cohen's kappa between the two is reported.
3. Keep a held-out split that `ml/train.py` never sees (the sample labels are used for both
   training and the matching suite, so `learned` metrics on them are optimistic).
