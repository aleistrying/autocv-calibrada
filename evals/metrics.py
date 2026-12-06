"""Ranking and agreement metrics (small, dependency-light, easy to explain)."""

import math

import numpy as np
from sklearn.metrics import average_precision_score, cohen_kappa_score


def precision_at_k(relevant: list[bool], k: int) -> float:
    top = relevant[:k]
    return sum(top) / k if k else 0.0


def ndcg_at_k(gains: list[float], k: int) -> float:
    def dcg(g):
        return sum(x / math.log2(i + 2) for i, x in enumerate(g[:k]))

    ideal = dcg(sorted(gains, reverse=True))
    return dcg(gains) / ideal if ideal > 0 else 0.0


def mrr(relevant: list[bool]) -> float:
    return next((1 / (i + 1) for i, r in enumerate(relevant) if r), 0.0)


def pr_auc(y_true: list[int], scores: list[float]) -> float:
    return float(average_precision_score(y_true, scores)) if 0 < sum(y_true) < len(y_true) else 0.0


def kappa(a: list[str], b: list[str]) -> float:
    return float(cohen_kappa_score(a, b)) if len(set(a) | set(b)) > 1 else 1.0


def p95(values: list[float]) -> float:
    return float(np.percentile(values, 95)) if values else 0.0


def set_prf(pred: set, gold: set) -> tuple[float, float, float]:
    """Precision, recall and F1 of a predicted set against a gold set (both empty = perfect)."""
    if not pred and not gold:
        return 1.0, 1.0, 1.0
    tp = len(pred & gold)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(gold) if gold else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def binary_prf(y_true: list[int], y_pred: list[int]) -> tuple[float, float, float]:
    """Precision, recall and F1 for the positive class of a yes/no decision (e.g. 'shown as strong')."""
    tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t and p)
    fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if p and not t)
    fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t and not p)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return prec, rec, (2 * prec * rec / (prec + rec) if prec + rec else 0.0)


def context_precision(relevant: list[bool]) -> float:
    """Rank-aware precision of retrieved context (RAGAS-style): mean of precision@k at each relevant rank.

    1.0 means every relevant chunk was ranked above every irrelevant one; 0.0 means nothing relevant was retrieved.
    """
    hits, total = 0, 0.0
    for i, r in enumerate(relevant):
        if r:
            hits += 1
            total += hits / (i + 1)
    return total / hits if hits else 0.0


def context_recall(retrieved: set, relevant: set) -> float:
    """Share of the relevant documents that made it into the retrieved context."""
    return len(retrieved & relevant) / len(relevant) if relevant else 1.0


def macro_f1(y_true: list[str], y_pred: list[str], classes: list[str]) -> float:
    """Unweighted mean of the per-class F1 (a class absent from both gold and prediction is skipped)."""
    f1s = []
    for c in classes:
        t = [int(x == c) for x in y_true]
        p = [int(x == c) for x in y_pred]
        if any(t) or any(p):
            f1s.append(binary_prf(t, p)[2])
    return sum(f1s) / len(f1s) if f1s else 0.0


def class_report(y_true: list, y_pred: list, prefix: str = "", labels: list | None = None) -> dict[str, float]:
    """Accuracy next to the imbalance-aware numbers for one classification decision.

    Keys (each starting with `prefix`):
    - n_<class>: gold items of that class (the class distribution);
    - accuracy, and macro_f1: mean F1 over the classes, so a rare class weighs as much as a common one;
    - precision_<class>, recall_<class> (a class that is never predicted has precision 0);
    - majority_accuracy, majority_macro_f1: the score of always answering the most common gold class.
    Accuracy alone rewards guessing the majority class: read it next to the baseline and macro-F1.
    """
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred have different lengths")
    if not y_true:
        return {}
    t, p = [str(c) for c in y_true], [str(c) for c in y_pred]
    classes = [str(c) for c in labels] if labels else sorted(set(t) | set(p))
    out: dict[str, float] = {f"{prefix}n_{c}": float(t.count(c)) for c in classes}
    out[f"{prefix}accuracy"] = sum(a == b for a, b in zip(t, p, strict=True)) / len(t)
    out[f"{prefix}macro_f1"] = macro_f1(t, p, classes)
    for c in classes:
        prec, rec, _ = binary_prf([int(x == c) for x in t], [int(x == c) for x in p])
        out[f"{prefix}precision_{c}"], out[f"{prefix}recall_{c}"] = prec, rec
    majority = max(classes, key=lambda c: t.count(c))  # ties: the first class in `classes`
    out[f"{prefix}majority_accuracy"] = t.count(majority) / len(t)
    out[f"{prefix}majority_macro_f1"] = macro_f1(t, [majority] * len(t), classes)
    return out
