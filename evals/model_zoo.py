"""Model zoo: does a different ML model change the results of the learned scorer?

    python -m evals.model_zoo                    # 5 seeds x 5-fold CV on data/labels/labels_sample.csv
    python -m evals.model_zoo --seeds 0 1 2 --folds 4 --labels PATH

Every model sees the same inputs the learned scorer is trained on (ml/features.py: the base scorers plus gate
and missingness flags) for the same labelled (user, posting) pairs the matching suite uses. The weighted
formula is the baseline and needs no training.

How a trained model is scored without cheating: stratified k-fold cross-validation. Each pair gets its score
from a model that never saw that pair in training ("out-of-fold"). With those scores we rank each user's
postings exactly like the matching suite (a FAIL gate goes last) and compute:

- nDCG@10, precision@5, precision@10, MRR per user, then averaged (gain: strong=2, possible=1, not=0)
- PR-AUC over all pairs on the raw score (positive = strong or possible), as the matching suite computes it,
  and Spearman between the ranked score (FAIL last) and the gain
- label accuracy and macro-F1 for strong / possible / not: the same model family trained as a 3-class
  classifier, out-of-fold too; the weighted baseline uses its own fit label (weak counts as not)

The split depends on the seed, so the whole thing is repeated for several seeds and reported as mean ± std.
Results are printed as a markdown table, written to evals/reports/model_zoo.md and logged to MLflow.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

from backend.app.config import REPO_ROOT, get_settings
from evals.agreement import spearman
from evals.history import dataset_hash, git_sha
from evals.metrics import mrr, ndcg_at_k, pr_auc, precision_at_k
from evals.tracking import log_run
from ml.features import FEATURE_NAMES, feature_dict, to_row
from ml.fixture_views import REFERENCE_NOW, posting_views, profile_view, source_id_to_view_id
from ml.gates import evaluate_gates
from ml.labels import read_label_rows
from ml.score import score_many

LABELS = REPO_ROOT / "data" / "labels" / "labels_sample.csv"
REPORT = REPO_ROOT / "evals" / "reports" / "model_zoo.md"
GAIN = {"strong": 2.0, "possible": 1.0, "not": 0.0}
CLASSES = ["not", "possible", "strong"]
BASELINE = "weighted (no training)"
METRICS = ["ndcg_at_10", "precision_at_5", "precision_at_10", "mrr", "pr_auc", "spearman", "label_accuracy",
           "label_macro_f1"]


@dataclass
class Pairs:
    """The labelled (user, posting) pairs, one row each."""

    X: np.ndarray  # features, columns = FEATURE_NAMES
    label: list[str]  # rubric label (labels_sample.csv, synthetic): strong / possible / not
    user: list[str]
    fail: np.ndarray  # True when a FAIL gate hides the posting in the feed
    weighted_fit: np.ndarray  # the live scorer's fit
    weighted_label: list[str]  # the live scorer's label, weak mapped to not
    posting: list[str] = field(default_factory=list)  # posting source id (fx-001, ...)


def build_pairs(labels_path: Path = LABELS) -> Pairs:
    """Score every labelled pair once with the weighted scorer and keep its features (as ml/train.py does)."""
    return featurize(read_label_rows(labels_path))


def featurize(rows: list[dict], catalog: bool = False) -> Pairs:
    """Features of the active (user, posting_source_id, label) rows, in user order. The corpus scorers (TF-IDF,
    BM25, RRF) are fitted on the user's labelled postings, as the matching suite does, or with `catalog` on every
    active fixture posting, so pairs from different label sets get comparable features."""
    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views() if v.status == "active"}  # same pairs as the matching suite
    source = {i: sid for sid, i in id_map.items()}
    X, label, user, fail, fit, wlabel, posting = [], [], [], [], [], [], []
    for u in sorted({r["user"] for r in rows}):
        profile = profile_view(u)
        wanted = {id_map[r["posting_source_id"]]: r["label"] for r in rows
                  if r["user"] == u and id_map.get(r["posting_source_id"]) in views}
        pool = list(views.values()) if catalog else [views[i] for i in wanted]
        for m in score_many(profile, pool, REFERENCE_NOW, "weighted"):
            if m.posting_id not in wanted:
                continue
            gates = evaluate_gates(profile, views[m.posting_id], REFERENCE_NOW)
            scorer_values = {s.name: s.value for s in m.scorers}
            X.append(to_row(feature_dict(scorer_values, gates, m.coverage, views[m.posting_id])))
            label.append(wanted[m.posting_id])
            user.append(u)
            fail.append(m.eligibility == "FAIL")
            fit.append(scorer_values["weighted"])
            wlabel.append("not" if m.fit_label == "weak" else m.fit_label)
            posting.append(source[m.posting_id])
    return Pairs(np.array(X), label, user, np.array(fail), np.array(fit), wlabel, posting)


def make_models(seed: int) -> dict:
    """The candidates. Scale-sensitive models get a StandardScaler; trees do not need one."""
    return {
        "logistic (live learned)": Pipeline([("scale", StandardScaler()), ("clf", LogisticRegression(
            class_weight="balanced", max_iter=2000, C=1.0))]),
        "random forest": RandomForestClassifier(n_estimators=200, min_samples_leaf=2, class_weight="balanced",
                                                random_state=seed),
        "hist gradient boosting": HistGradientBoostingClassifier(max_iter=100, learning_rate=0.1,
                                                                 min_samples_leaf=5, class_weight="balanced",
                                                                 random_state=seed),
        "linear SVM (calibrated)": Pipeline([("scale", StandardScaler()), ("clf", CalibratedClassifierCV(
            LinearSVC(class_weight="balanced", C=1.0, random_state=seed), cv=3))]),
        "kNN (k=5)": Pipeline([("scale", StandardScaler()), ("clf", KNeighborsClassifier(n_neighbors=5))]),
    }


def ranking_metrics(score: np.ndarray, pairs: Pairs) -> dict[str, float]:
    """Rank each user's postings by score with FAIL gates last (as the feed does), then average per user."""
    shown = np.where(pairs.fail, score - 2.0, score)  # scores are 0..1, so -2 puts every FAIL below the rest
    gains = np.array([GAIN[x] for x in pairs.label])
    per_user: dict[str, list[float]] = {m: [] for m in ("ndcg_at_10", "precision_at_5", "precision_at_10", "mrr")}
    for u in sorted(set(pairs.user)):
        idx = [i for i, x in enumerate(pairs.user) if x == u]
        ranked = sorted(idx, key=lambda i: -shown[i])
        g = [float(gains[i]) for i in ranked]
        rel = [x > 0 for x in g]
        per_user["ndcg_at_10"].append(ndcg_at_k(g, 10))
        per_user["precision_at_5"].append(precision_at_k(rel, 5))
        per_user["precision_at_10"].append(precision_at_k(rel, 10))
        per_user["mrr"].append(mrr(rel))
    out = {k: float(np.mean(v)) for k, v in per_user.items()}
    out["pr_auc"] = pr_auc([int(x > 0) for x in gains], score.tolist())  # raw score, as the matching suite
    rho = spearman(shown.tolist(), gains.tolist())
    out["spearman"] = 0.0 if rho is None else rho
    return out


def label_metrics(predicted: list[str], pairs: Pairs) -> dict[str, float]:
    """3-class agreement with the rubric label; a FAIL gate always shows as not (the feed hides it)."""
    pred = ["not" if f else p for p, f in zip(predicted, pairs.fail, strict=True)]
    return {"label_accuracy": float(accuracy_score(pairs.label, pred)),
            "label_macro_f1": float(f1_score(pairs.label, pred, labels=CLASSES, average="macro", zero_division=0))}


def evaluate_model(name: str, pairs: Pairs, seed: int, folds: int) -> dict[str, float]:
    """Out-of-fold binary scores (ranking metrics) and out-of-fold 3-class labels (label metrics)."""
    y_bin = np.array([int(GAIN[x] > 0) for x in pairs.label])
    y3 = np.array(pairs.label)
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    score = cross_val_predict(make_models(seed)[name], pairs.X, y_bin, cv=cv, method="predict_proba")[:, 1]
    labels = cross_val_predict(make_models(seed)[name], pairs.X, y3, cv=cv)
    return ranking_metrics(score, pairs) | label_metrics(list(labels), pairs)


def run_zoo(labels_path: Path = LABELS, seeds: tuple[int, ...] = (0, 1, 2, 3, 4), folds: int = 5) -> list[dict]:
    """One row per model: {"model", "<metric>", "<metric>_std"}. The baseline row is first and has std 0."""
    pairs = build_pairs(labels_path)
    smallest_class = min(pairs.label.count(c) for c in CLASSES)
    if smallest_class < folds:
        raise SystemExit(f"only {smallest_class} pairs in the rarest label: use --folds {smallest_class} or less")
    base = ranking_metrics(pairs.weighted_fit, pairs) | label_metrics(pairs.weighted_label, pairs)
    rows = [{"model": BASELINE, **base, **{f"{m}_std": 0.0 for m in METRICS}}]
    for name in make_models(0):
        per_seed = [evaluate_model(name, pairs, seed, folds) for seed in seeds]
        row = {"model": name}
        for m in METRICS:
            values = [r[m] for r in per_seed]
            row[m], row[f"{m}_std"] = float(np.mean(values)), float(np.std(values))
        rows.append(row)
    for r in rows:
        r["n_pairs"] = len(pairs.label)
    return rows


def to_markdown(rows: list[dict], seeds: tuple[int, ...], folds: int, labels_name: str) -> str:
    counts = rows[0]["n_pairs"]
    lines = [f"Model zoo on `{labels_name}`: {counts} labelled pairs, {len(FEATURE_NAMES)} features, "
             f"{folds}-fold stratified CV x seeds {list(seeds)} (mean ± std over seeds). "
             f"Embeddings: {get_settings().EMBED_PROVIDER}.", "",
             "| model | " + " | ".join(METRICS) + " |", "|---|" + "---:|" * len(METRICS)]
    for r in rows:
        cells = [f"{r[m]:.3f}" + (f" ± {r[m + '_std']:.3f}" if r[m + "_std"] > 0 else "") for m in METRICS]
        lines.append(f"| {r['model']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def log_to_mlflow(rows: list[dict], seeds: tuple[int, ...], folds: int, labels_path: Path, table: str) -> int:
    """One MLflow run per model in the experiment "calibrada-model-zoo"; returns how many were logged."""
    s = get_settings()
    params = {"labels": labels_path.name, "dataset_hash": dataset_hash(labels_path), "seeds": list(seeds),
              "folds": folds, "features": ",".join(FEATURE_NAMES), "embed_provider": s.EMBED_PROVIDER,
              "git_sha": git_sha() or "", "baseline": BASELINE}
    logged = 0
    for r in rows:
        metrics = {k: v for k, v in r.items() if k != "model"}
        logged += log_run("calibrada-model-zoo", r["model"], params | {"model": r["model"]}, metrics,
                          texts={"model_zoo.md": table})
    return logged


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", type=Path, default=LABELS)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--folds", type=int, default=5)
    args = ap.parse_args()
    seeds = tuple(args.seeds)
    rows = run_zoo(args.labels, seeds, args.folds)
    table = to_markdown(rows, seeds, args.folds, args.labels.name)
    print(table)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("# Model zoo: does a different ML model change the results?\n\n" + table, encoding="utf-8")
    logged = log_to_mlflow(rows, seeds, args.folds, args.labels, table)
    print(f"written to {REPORT.relative_to(REPO_ROOT)}; MLflow runs logged: {logged}")


if __name__ == "__main__":
    main()
