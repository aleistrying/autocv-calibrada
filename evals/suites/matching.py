"""Matching suite: every scorer ranks the labelled postings of each user, as the feed would (FAIL last).

Metrics per scorer: precision@5, precision@10, nDCG@10 (strong=2, possible=1), MRR, PR-AUC.
Variant "gates": false-exclusion rate (relevant pairs blocked by a FAIL gate), overall and per profession.
Variant "feed_threshold": precision / recall / F1 of what the feed actually decides, with the active scorer's
thresholds: "shown as strong" vs the label "strong", and "shown at all" (strong or possible) vs strong|possible.
Each decision also gets accuracy, macro-F1 and the always-the-majority-class baseline, because the labels are
skewed (most pairs are "not").
Variant "feed_classes": the 3-class label the feed shows (strong / possible / not, where weak or a FAIL gate is
"not") vs the rubric label (labels_sample.csv, synthetic): class distribution n_<class>, accuracy, macro-F1,
per-class precision and recall, and the majority baseline.
The "gates" variant also reports the gate decision (FAIL vs not) against "the label says not" on every pair.
"""

from __future__ import annotations

import csv
from collections import defaultdict

from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from evals.metrics import binary_prf, class_report, mrr, ndcg_at_k, pr_auc, precision_at_k
from ml.fixture_views import (
    REFERENCE_NOW,
    fixture_postings,
    posting_views,
    profile_view,
    source_id_to_view_id,
)
from ml.score import score_many

LABELS = REPO_ROOT / "data" / "labels" / "labels_sample.csv"
GAIN = {"strong": 2.0, "possible": 1.0, "not": 0.0}
CLASSES = ["strong", "possible", "not"]


def shown_class(eligibility: str, fit_label: str) -> str:
    """The label a user sees for a pair: a FAIL gate hides the job and "weak" is not recommended, so both are "not"."""
    return fit_label if eligibility != "FAIL" and fit_label in ("strong", "possible") else "not"


def decision_report(prefix: str, y_true: list[int], y_pred: list[int]) -> dict[str, float]:
    """Accuracy, macro-F1 and the majority baseline of a yes/no decision (positive-class P/R/F1 are kept apart)."""
    rep = class_report(["yes" if y else "no" for y in y_true], ["yes" if y else "no" for y in y_pred],
                       labels=["yes", "no"])
    return {f"{prefix}{k}": rep[k] for k in ("n_yes", "n_no", "accuracy", "macro_f1", "majority_accuracy",
                                            "majority_macro_f1")}


def run(run_id: str, labels_path=LABELS) -> list:
    with open(labels_path, encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views() if v.status == "active"}
    profession = {i: p["profession"] for i, p in enumerate(fixture_postings(), start=1)}
    per_scorer: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    pooled: dict[str, tuple[list[int], list[float]]] = defaultdict(lambda: ([], []))
    excluded: dict[str, list[int]] = defaultdict(list)
    n_pairs = 0
    decisions: dict[str, list[int]] = defaultdict(list)
    for user in sorted({r["user"] for r in labels}):
        user_labels = {id_map[r["posting_source_id"]]: r["label"] for r in labels
                       if r["user"] == user and id_map.get(r["posting_source_id"]) in views}
        cands = [views[i] for i in user_labels]
        results = score_many(profile_view(user), cands, REFERENCE_NOW, active="weighted")
        n_pairs += len(results)
        for m in results:
            human = user_labels[m.posting_id]
            visible = m.eligibility != "FAIL"
            decisions["true_strong"].append(int(human == "strong"))
            decisions["pred_strong"].append(int(visible and m.fit_label == "strong"))
            decisions["true_shown"].append(int(GAIN[human] > 0))
            decisions["pred_shown"].append(int(visible and m.fit_label in ("strong", "possible")))
            decisions["true_class"].append(human)
            decisions["pred_class"].append(shown_class(m.eligibility, m.fit_label))
            decisions["true_not"].append(int(human == "not"))
            decisions["pred_fail"].append(int(not visible))
            if GAIN[user_labels[m.posting_id]] > 0:
                excluded[profession[m.posting_id]].append(int(m.eligibility == "FAIL"))
        for scorer in [s.name for s in results[0].scorers]:
            ranked = sorted(results, key=lambda m, s=scorer: -(next(x.value for x in m.scorers if x.name == s)
                                                                 if m.eligibility != "FAIL" else -1.0))
            gains = [GAIN[user_labels[m.posting_id]] for m in ranked]
            rel = [g > 0 for g in gains]
            bucket = per_scorer[scorer]
            bucket["precision_at_5"].append(precision_at_k(rel, 5))
            bucket["precision_at_10"].append(precision_at_k(rel, 10))
            bucket["ndcg_at_10"].append(ndcg_at_k(gains, 10))
            bucket["mrr"].append(mrr(rel))
            ys, ss = pooled[scorer]
            for m in results:
                ys.append(int(GAIN[user_labels[m.posting_id]] > 0))
                ss.append(next(x.value for x in m.scorers if x.name == scorer))
    h = dataset_hash(labels_path, REPO_ROOT / "data" / "fixtures" / "postings.jsonl")
    runs = []
    for scorer, metrics in per_scorer.items():
        values = {k: sum(v) / len(v) for k, v in metrics.items()}
        values["pr_auc"] = pr_auc(*pooled[scorer])
        note = "trained on these labels: optimistic until the team adds held-out labels" if scorer == "learned" else ""
        runs.append(make_run("matching", scorer, labels_path.name, h, n_pairs, values, run_id, note))
    sp, sr, sf = binary_prf(decisions["true_strong"], decisions["pred_strong"])
    vp, vr, vf = binary_prf(decisions["true_shown"], decisions["pred_shown"])
    runs.append(make_run("matching", "feed_threshold", labels_path.name, h, n_pairs,
                         {"strong_precision": sp, "strong_recall": sr, "strong_f1": sf,
                          "shown_precision": vp, "shown_recall": vr, "shown_f1": vf,
                          **decision_report("strong_", decisions["true_strong"], decisions["pred_strong"]),
                          **decision_report("shown_", decisions["true_shown"], decisions["pred_shown"])}, run_id,
                         "decisions of the weighted scorer at its thresholds, FAIL gates hidden"))
    runs.append(make_run("matching", "feed_classes", labels_path.name, h, n_pairs,
                         class_report(decisions["true_class"], decisions["pred_class"], labels=CLASSES), run_id,
                         "label shown by the feed (weak or FAIL = not) vs the rubric label"))
    all_ex = [x for xs in excluded.values() for x in xs]
    gate_metrics = {"false_exclusion_rate": sum(all_ex) / len(all_ex) if all_ex else 0.0}
    gate_metrics |= {f"false_exclusion_{p}": sum(x) / len(x) for p, x in sorted(excluded.items())}
    gate_metrics |= decision_report("fail_vs_not_", decisions["true_not"], decisions["pred_fail"])
    runs.append(make_run("matching", "gates", labels_path.name, h, len(all_ex), gate_metrics, run_id,
                         "n = relevant pairs (strong/possible); false_exclusion_* is the share blocked by a FAIL "
                         f"gate; fail_vs_not_* is the gate decision on all {n_pairs} pairs"))
    return runs
