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
