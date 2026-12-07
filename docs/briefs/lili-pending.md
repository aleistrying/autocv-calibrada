# Lili: what is still pending (as of Mon Dec 7)

Read `docs/briefs/lili.md` first (your area and files). This page is the short list of what is left, how to
prove each item, and what was done for you while you labelled, so you can review it instead of redoing it.

## 1. Deadlines

| When | What | Where |
|---|---|---|
| **Tue Dec 8** | Tick your PRs on #45, post the short write-up and the 5 hardest-problem answers | issue #45 |
| **Tue Dec 8** | Your "What broke" card and context dump (paste the prompt from the issue into your own session) | issue #62 |
| Tue Dec 8 | Rehearsal #1; your numbers for the scorers / threshold slide | group chat, #45 |
| Wed Dec 9 | Fixes only. Rehearsal #2. D2L submission at 11:59 pm (team target 18:00) | `docs/PLAN.md` §2 |
| **Thu Dec 10** | You present: scorers comparison, threshold and why precision, confusion matrix, explanations | `docs/briefs/lili.md`, "You present" |

## 2. Done so far (from the Git history)

Yours (merged, so they count on the Team slide):
- **PR #5** `feat/ml-human-labels`: 50 synthetic profiles in 10 professions, 400 profile-posting pairs, the
  annotation sheets and the rubric (`data/labels/`), with a reproducibility test.
- **PR #13** `feat/ml-taxonomy-gates`: skill taxonomy to 306 rows with aliases, licences and degree aliases;
  hardened gates; `ml/reports/taxonomy_gates_report.md`.
- **PR #76** `feat/ml-scorer-comparison`: BM25 non-negative IDF, RRF ties, TF-IDF cache and empty-vocabulary
  fixes, level-0 skills excluded, cosine/dot/Euclidean equivalence tests; X01 before/after in
  `ml/reports/scorer_comparison_report.md`.
- Labelling (outside Git, reported on #88): 480 annotations on 400 pairs, 80 double-annotated, raw agreement
  92.5%, pooled Cohen's kappa 0.654, 6 disagreements.

Done by others in your area (not yours to claim): strong calibration and the grid search (#70, Alejandro),
cross-profession eval and its personas (#69, Alejandro), direction fit (#75, Alejandro), education matrix (#40,
Alejandro), the model zoo (#44, Alejandro), `/v1/skills/gaps` (skeleton, UI #9 by David).

Done for you on Dec 7 by Alejandro's agent, **pushed, PRs not opened yet** (review them, they are your area):

| Branch | What | Brief item |
|---|---|---|
| `feat/evals-team-labels` | the matching suite reads your labels: the 50 profiles load next to Ana and Ben, `MATCHING_LABELS=<csv>` picks the file (one adjudicated row per pair, checked), `MATCHING_SPLIT=dev\|test` runs one side of a fixed split by posting (balanced per profession, 216 / 184 pairs). No labels written | 2, 3, 4; test "split has no posting on both sides" |
| `feat/ml-stopwords-x02` | `LEXICAL_STOPWORDS=keep\|remove` and X02 run: no gain (TF-IDF PR-AUC 0.9301 → 0.9306, BM25 / hybrid / dense unchanged) because the profile text has no stop words; keep | 6 |
| `docs/ml-example-explanations` | README: 3 example predictions explained (real output on the fixtures) and where explanations can mislead | 5 |

## 3. Pending list (in priority order)

**L1. Put the adjudicated labels in the repo.** Nothing else in your area can be measured until they are.
- First settle **pair_009** (three different labels, #88): a person decides, with the rubric; never a scorer or
  an LLM. Answer to your #88 question: yes, a posting-disjoint dev split for calibration with a held-out test
  split is exactly item 4 of your brief, and `feat/evals-team-labels` implements it.
- Done when: `data/labels/labels_team.csv` (or your name for it) has `user, posting_source_id, label` and one row
  per pair (keep `pair_id` and the annotator columns if you like; extra columns are ignored), and a short note in
  `data/labels/README.md` gives the kappa and how disagreements were resolved.
- Prove: `MATCHING_LABELS=data/labels/labels_team.csv python scripts/dev.py eval --suite matching` runs with
  `n` = 340 (the 60 pairs on closed postings are skipped, see `data/labels/README.md`).

**L2. Scorer comparison on real labels (X01).**
- Done when: the X01 table (P@5, P@10, nDCG@10, MRR, PR-AUC per scorer) and the false-exclusion rate per
  profession are in `ml/reports/matching_report.md`, on the **test** split.
- Prove: `MATCHING_LABELS=... MATCHING_SPLIT=test python scripts/dev.py exp --id X01`.

**L3. Thresholds on dev, test once (item 4).**
- On dev only: pick the strong / possible thresholds from the `feed_threshold` precision and recall (aim:
  strong precision ≥ 0.8 with useful recall); change a category weight only with a sentence that justifies it.
  Then run test once and do not tune again.
- This also answers the open question on #45 (are the 0.70 strong threshold, the skills category or the labels
  the problem?). The model zoo said the hand-set cut-offs are the weak spot (#44, `docs/EXPERIMENTS.md`).
- Done when: `ml/reports/matching_report.md` has weighted vs cosine vs the others, the PR curve, a confusion
  matrix (the `feed_classes` row), per-profession errors and the 3 worst false positives. A threshold change
  needs the before/after `python scripts/dev.py eval` table in the PR.
- Prove: `MATCHING_LABELS=... MATCHING_SPLIT=dev python scripts/dev.py eval --suite matching`, then the same with
  `MATCHING_SPLIT=test`.

**L4. Review and merge the three branches in section 2** (or tell Alejandro what to change). Each touches your
files; a PR from them is Alejandro's, not yours, so they do not count toward your two.

**L5. Card reasons that can mislead** (`docs/KNOWN_ISSUES.md`, "Card reasons"; `ml/score.py:build_reasons`).
- The skills reason can quote the line of a skill the user lacks (Ana, fixture 27), and "1 of 2 must-have
  skills" is shown with the same green kind as "3 of 3".
- Done when: the quote names a matched skill or is dropped, a partial match is `kind="lower"`, a unit test
  covers both, and the matching eval is unchanged (reasons do not change scores).
- Prove: `python scripts/dev.py test`, then `python scripts/dev.py eval --suite matching`.

**L6. Tests from your brief still missing:** "threshold loaded from the artifact" (the learned artifact's
thresholds replace `DEFAULT_THRESHOLDS` in `ml/score.py`). Done when a unit test writes a small artifact to a
temporary `ML_ARTIFACT_DIR` with `ACTIVE_SCORER=auto` and checks the label uses its thresholds.
Prove: `python scripts/dev.py test`.

**L7. Optional, needs a real model and your labels:** X18 (LLM second opinion on borderline matches) and X20
(an LLM decides everything vs the formula, with Brayan) are `planned` in `evals/experiments.yaml`. Skip them
for Phase 1 unless L1-L3 are done; say so on the slide rather than show numbers you have not run.

Phase 2 (not now): the learned ranker and the `GroupShuffleSplit` fix in `ml/train.py`, MLflow logging for
`ml.train`.

## 4. Only you can do these

- The answers on #45 (write-up, 5 hardest-problem answers) and the context dump on #62, from your own session.
- Settling pair_009 with a person, and any human label.
- Your slide and speaking part, the rehearsals, a GitHub profile photo for the Team slide (optional, #45).
- Reviewing Brayan's PRs (review ring: Carlos → Lili → Brayan).
