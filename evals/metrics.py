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
