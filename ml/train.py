"""Train the learned scorer: LogisticRegression on scorer outputs + gate/missingness flags.

    python -m ml.train                       # uses data/labels/labels_sample.csv
    python -m ml.train --labels data/labels/team_labels.csv

Saves ml/artifacts/learned_v1.joblib (model, feature names, thresholds chosen on a validation split)
and ml/reports/learned_v1.json. Phase 2: once the artifact exists, ACTIVE_SCORER=auto uses it
(Phase 1 ranks with ACTIVE_SCORER=weighted).
Positive class = label "strong" or "possible". XGBoost/SHAP are optional extras (not wired by default).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from backend.app.config import REPO_ROOT, get_settings
from backend.app.shared import file_hash
from ml.features import FEATURE_NAMES, feature_dict, to_row
from ml.fixture_views import REFERENCE_NOW, posting_views, profile_view, source_id_to_view_id
from ml.gates import evaluate_gates
from ml.labels import read_label_rows
from ml.score import LEARNED_FILE, score_many

DEFAULT_LABELS = REPO_ROOT / "data" / "labels" / "labels_sample.csv"


def build_dataset(labels_path: Path) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Feature matrix X, binary target y and the label rows, scored with the weighted scorer."""
    rows = read_label_rows(labels_path)
    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views()}
    X, y, kept = [], [], []
    for user in sorted({r["user"] for r in rows}):
        profile = profile_view(user)
        results = {m.posting_id: m for m in score_many(profile, list(views.values()), REFERENCE_NOW, "weighted")}
        for r in (r for r in rows if r["user"] == user):
            vid = id_map.get(r["posting_source_id"])
            if vid not in views:
                continue
            m = results[vid]
            gates = evaluate_gates(profile, views[vid], REFERENCE_NOW)
            feats = feature_dict({s.name: s.value for s in m.scorers}, gates, m.coverage, views[vid])
            X.append(to_row(feats))
            y.append(1 if r["label"] in ("strong", "possible") else 0)
            kept.append(r)
    return np.array(X), np.array(y), kept


def train(labels_path: Path = DEFAULT_LABELS, out_dir: Path | None = None, seed: int = 42) -> dict:
    """Fit on a stratified 70/30 split; the "possible" threshold is the validation-F1 maximiser.

    Writes the joblib artifact to out_dir and ml/reports/learned_v1.json; returns that report (no model object).
    """
    out_dir = out_dir or get_settings().path(get_settings().ML_ARTIFACT_DIR)
    X, y, _ = build_dataset(labels_path)
    if len(set(y)) < 2:
        raise SystemExit("need both positive and negative labels to train")
    X_tr, X_val, y_tr, y_val = train_test_split(X, y, test_size=0.3, stratify=y, random_state=seed)
    model = Pipeline([("scale", StandardScaler()),
                      ("clf", LogisticRegression(class_weight="balanced", max_iter=2000, C=1.0))])
    model.fit(X_tr, y_tr)
    p_val = model.predict_proba(X_val)[:, 1]
    candidates = np.unique(np.round(p_val, 4))
    f1s = [f1_score(y_val, (p_val >= t).astype(int), zero_division=0) for t in candidates]
    t_possible = float(candidates[int(np.argmax(f1s))]) if len(candidates) else 0.5
    t_strong = float(min(0.95, max(t_possible + 0.15, (t_possible + 1) / 2)))
    data_hash = file_hash(labels_path, length=12)
    metrics = {"n_train": int(len(y_tr)), "n_val": int(len(y_val)),
               "val_pr_auc": float(average_precision_score(y_val, p_val)),
               "val_f1": float(max(f1s) if f1s else 0.0)}
    artifact = {"model": model, "features": FEATURE_NAMES,
                "thresholds": {"strong": t_strong, "possible": t_possible},
                "version": f"learned_v1:{data_hash}", "labels_path": str(labels_path), "metrics": metrics}
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, out_dir / LEARNED_FILE)
    coefs = dict(zip(FEATURE_NAMES, model.named_steps["clf"].coef_[0].round(4).tolist(), strict=True))
    report = {k: v for k, v in artifact.items() if k != "model"} | {"coefficients": coefs}
    reports = REPO_ROOT / "ml" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "learned_v1.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    report = train(args.labels, args.out)
    print(json.dumps({k: report[k] for k in ("version", "thresholds", "metrics")}, indent=2))


if __name__ == "__main__":
    main()
