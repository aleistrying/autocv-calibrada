# Lili — matching, gates, scorers, the weighted ranker

Read `docs/briefs/00-everyone.md` first.

**You own:** `ml/` (gates, scorers, features, train, score), `data/taxonomy/`, `data/labels/`, the
matching eval suite (`evals/suites/matching.py`), and the shared contract `ml/contracts.py`.

**Why it matters:** the filter is our unique selling point. If it shows irrelevant jobs, the product is
garbage. If it hides good jobs from career changers, it hurts people. Your numbers are the core of
the evaluation slides.

## Phase 1 work, in order
1. **Taxonomy and gates** (PR 1). Grow `data/taxonomy/skills.csv` to about 300 skills with aliases, keeping `C++`,
   `C#`, `.NET`, `R` intact, and degree aliases (BSc/BEng/Bachelor…). Add licences like P.Eng. and CPA. Harden the gates:
   remote-in-Canada counts as a location PASS, "or equivalent experience" softens education,
   "French preferred" is not a gate, and unknown is never FAIL. Every gate quotes the posting.
2. **Labels** (PR 2, send the sheet by **Thu Dec 3 evening**). Generate 20 synthetic profiles covering 10
   professions: software, data, cybersecurity, mechanical, architecture/CAD, insurance, legal, nursing,
   accounting and trades, plus career changers. Build 200 profile–posting pairs that include near misses and
   transferable cases. Write the 1-page rubric (strong / possible / not, judged on evidence, not on hiring
   chance). Give each person 40 pairs **without any score visible**; 40 pairs get labelled twice for Cohen's
   kappa, and you adjudicate disagreements. Never use our scorers or an LLM to make labels. In Phase 1
   the labels are the **answer key for evaluation only**: nothing is trained on them.
3. **Scorer comparison** (PR 3). All scorers already exist in `ml/scorers.py` (skill_coverage, jaccard,
   tfidf_cosine, bm25, dense_cosine, maxsim, hybrid_rrf, weighted, learned). Make each one good,
   then run the matching suite on the real labels: P@5, P@10, nDCG@10, MRR, PR-AUC, and the
   false-exclusion rate per profession. Note that cosine, dot product and Euclidean distance rank identically on
   normalized vectors, so the comparison is about what we compare (whole text vs per-requirement maxsim,
   lexical vs semantic, fusion), not the formula.
4. **Tune the weighted ranker** (PR 4). **Decision: the Phase 1 ranker is the `weighted` formula**, deterministic
   and explainable, as in our proposal. Split the labels by posting into a dev half and a test half. On dev,
   adjust the category weights only if a change is justified in words, and pick the strong/possible thresholds
   with the `feed_threshold` precision/recall numbers (aim for precision ≥ 0.8 on "strong" with useful recall).
   Evaluate on test once. Write `ml/reports/matching_report.md` with: weighted vs cosine vs the other scorers,
   the PR curve, a confusion matrix, per-profession errors and the 3 worst false positives. The learned ranker
   (`ml/train.py`) is Phase 2; leave it in place but don't spend Phase 1 time on it.
5. **Explanations** (PR 5). Give the top 3 factors in plain words for every card ("Has evidence for 4 of 5 must-have
   skills"), plus 3 example predictions explained in the README. State where explanations can mislead
   (they describe the model, not the employer's decision).
6. **Stop-word experiment** (small, Sun/Mon). Compare TF-IDF with vs without stop words vs dense, on the same pairs, and
   report one table. This settles the "remove stop words or not" question with evidence.
7. **Skill gaps across saved jobs** (`/v1/skills/gaps`), showing which jobs each gap comes from.

## Due Tue Dec 8: your part of the final presentation

Your GitHub issue lists it: at least 2 merged PRs of your own from `feat/<area>-<thing>` branches, a short
write-up of what you built, and answers to the hardest-problem questions. The contributions slide is checked
against the Git history, so only merged work counts. Issue: **#45**.

**Open question for you (#45):** with Claude Haiku extraction on 158 real postings one person rated, all 6
postings labelled strong were rated 2/5 or lower for skills. Is that the skills category, the 0.70 strong
threshold, or the labels? The model zoo (#44, `docs/EXPERIMENTS.md`) points at the thresholds: trained 3-class
models get macro-F1 0.85-0.91 on strong / possible / not vs 0.70 for the hand-set cut-offs, while no trained
model ranks better than the weighted formula.

## Tests you own (aim for 8+)
Cross-profession regression (mechanical engineer gets no software-developer job labelled strong; architect with
CAD isn't blocked from CAD drafting; insurance + cyber gets the domain bonus; nursing never shown to the
data analyst); unknown ≠ FAIL; French preferred; split has no posting on both sides; threshold loaded
from the artifact; scorer outputs within range.


## Experiments you own (see `docs/EXPERIMENTS.md`)
X01 (scorers vs cosine, ready now), X02 (stop words), X18 (LLM second opinion on borderline matches) and
X20 (an LLM decides everything vs our formula, with Brayan). X03 (learned vs weighted) is Phase 2; the model
zoo (#44) already compares weighted with five trained model families on today's labels. The matching suite also reports precision, recall and F1 of the strong/shown thresholds
(`feed_threshold`): use those to pick the thresholds, not by eye.

## Phase 2+ (after Dec 10)
The learned ranker, per user, trained from 👍/👎 and application outcomes. First fix in `ml/train.py`: it
splits at random, so one posting can land in both train and validation. Use GroupShuffleSplit by posting
and keep a test split it never sees. Then add a cross-encoder reranker, calibrate probabilities, run
market-insight aggregates for the learning module.

## You present
Scorers comparison, threshold and why precision, confusion matrix, explanations. In Q&A, be ready for:
"why hand-set weights and not a trained model?" (deterministic, explainable, no training data needed; Phase 2
learns per-user weights from clicks), "how do you know there's no leakage?", "why not just cosine?", "what does the explanation not tell you?".
