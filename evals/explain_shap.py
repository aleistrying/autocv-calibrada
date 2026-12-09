"""SHAP explainability for the trained matching models and the shipped weighted formula.

    python scripts/dev.py shap            # or: python -m evals.explain_shap [--out DIR]

Needs `shap` and `matplotlib` (requirements-extras.txt); the app and the tests never import this module at run time.

Data and leakage: the models are fitted on the team's human labels, DEV side only (`evals.train_human.human_rows`,
the posting-disjoint split of `evals/calibrate_human.py`), on the same 13 features the model zoo uses
(`ml/features.py`). SHAP values and every plot come from the TEST side, which no model has seen. The target is
"relevant" = Strong or Possible, as in the learned scorer.

- Random forest (the trained model that tied the formula in the zoo): `shap.TreeExplainer`, interventional, DEV as
  background, output = P(relevant). Values + base value add up to the model's probability (checked).
- Logistic regression (the learned scorer): `shap.LinearExplainer` on the standardized features, DEV as background,
  output = log-odds. Values + base value add up to the decision function (checked).
- Weighted formula: the shipped score is a weighted sum of six category scores (skills 40, experience 15, location
  15, education 10, domain 10, preferences 10; `ml/scorers.py`). A sum is additive, so the contribution of category i
  is exactly w_i * (x_i - E[x_i]), its SHAP value under feature independence. We compute that closed form and check
  it against `shap.KernelExplainer` on the same wrapped function. Unknown categories (the shipped formula drops them
  and renormalizes) are filled with the DEV mean here so the function stays a plain weighted sum; direction blending
  and the freshness penalty are left out.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

CLASSES = ["not", "possible", "strong"]
CATEGORY_WEIGHTS = {"skills": 40, "experience": 15, "location": 15, "education": 10, "domain": 10,
                    "preferences": 10}
CATEGORY_PLAIN = {"skills": "skills match", "experience": "years of experience", "location": "location and work mode",
                  "education": "education", "domain": "industry match", "preferences": "title and salary preference"}
ADDITIVITY_TOLERANCE = 1e-6


def positive(labels: list[str]) -> np.ndarray:
    """1 for Strong or Possible, 0 for Not."""
    return np.array([int(x != "not") for x in labels])


# ------------------------------------------------------------------ models
def fit_models(X_dev: np.ndarray, y_dev: np.ndarray, seed: int = 0) -> dict:
    """The zoo's logistic regression and random forest, fitted on DEV only."""
    from evals.model_zoo import make_models

    models = make_models(seed)
    out = {"logistic regression": models["logistic (live learned)"], "random forest": models["random forest"]}
    for m in out.values():
        m.fit(X_dev, y_dev)
    return out


def _background(X: np.ndarray):
    """Every DEV row as the background (shap would otherwise subsample to 100)."""
    import shap

    return shap.maskers.Independent(X, max_samples=len(X))


def tree_shap(rf, X_dev: np.ndarray, X_test: np.ndarray) -> tuple[np.ndarray, float]:
    """(values on TEST in probability units, base value) for P(relevant)."""
    import shap

    exp = shap.TreeExplainer(rf, data=_background(X_dev), feature_perturbation="interventional",
                             model_output="probability")
    values = np.asarray(exp.shap_values(X_test, check_additivity=False))
    if values.ndim == 3:  # (rows, features, classes) in recent shap releases
        values = values[:, :, list(rf.classes_).index(1)]
    base = np.atleast_1d(np.asarray(exp.expected_value, dtype=float))
    return values, float(base[-1] if base.size > 1 else base[0])


def linear_shap(pipeline, X_dev: np.ndarray, X_test: np.ndarray) -> tuple[np.ndarray, float]:
    """(values on TEST in log-odds, base value) for the scaled logistic regression, in the original feature units."""
    import shap

    scaler, clf = pipeline.named_steps["scale"], pipeline.named_steps["clf"]
    exp = shap.LinearExplainer(clf, _background(scaler.transform(X_dev)))
    values = np.asarray(exp.shap_values(scaler.transform(X_test)))
    return values, float(np.atleast_1d(exp.expected_value)[0])


def check_additivity(values: np.ndarray, base: float, output: np.ndarray) -> float:
    """Largest |base + sum(values) - model output| over the rows."""
    return float(np.max(np.abs(base + values.sum(axis=1) - output)))


# ------------------------------------------------------------------ the weighted formula
def formula_function(columns: list[str]):
    """The additive wrapper: category scores in `columns` order -> sum(w_i * x_i) / sum(w_i) over those columns."""
    w = np.array([CATEGORY_WEIGHTS[c] for c in columns], dtype=float)
    w = w / w.sum() * (w.sum() / 100.0)  # keep the shipped weights: a fit of 1.0 needs every category at 1.0

    def f(X: np.ndarray) -> np.ndarray:
        return np.asarray(X, dtype=float) @ w

    return f, w


def formula_shap(C_dev: np.ndarray, C_test: np.ndarray, columns: list[str], kernel_background: int = 30,
                 seed: int = 0) -> dict:
    """Closed-form contributions w_i * (x_i - mean_i) on TEST, and the same numbers from shap.KernelExplainer.

    The closed form uses the mean of the whole DEV background; KernelExplainer gets a smaller background sample, so
    the check compares them on that same sample's mean (the exact statement: Kernel SHAP of a linear function with an
    independent background is w_i * (x_i - mean of the background))."""
    import shap

    f, w = formula_function(columns)
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(C_dev), size=min(kernel_background, len(C_dev)), replace=False)
    background = C_dev[idx]
    exact = w * (C_test - background.mean(axis=0))
    kernel = shap.KernelExplainer(f, background)
    from_kernel = np.asarray(kernel.shap_values(C_test, silent=True))
    return {"values": w * (C_test - C_dev.mean(axis=0)), "base": float(f(C_dev).mean()), "weights": w,
            "max_abs_diff_vs_kernel": float(np.max(np.abs(exact - from_kernel))),
            "kernel_background": int(len(background))}


# ------------------------------------------------------------------ plain words
def describe(name: str, value: float, shap_value: float, unit: str) -> str:
    """One driver in words: 'must-have skills you have = 0.75 (+0.21)'."""
    from ml.features import PLAIN

    flags = {"has_fail_gate": ("a requirement failed", "no requirement failed"),
             "no_must_skills": ("no must-have skills listed", "must-have skills listed"),
             "salary_known": ("salary listed", "salary not listed")}
    if name in flags:
        return f"{flags[name][0] if value >= 0.5 else flags[name][1]} ({shap_value:+.2f} {unit})"
    plain = PLAIN.get(name) or CATEGORY_PLAIN.get(name) or name
    return f"{plain} = {value:.2f} ({shap_value:+.2f} {unit})"


def explain_in_words(feature_names: list[str], x: np.ndarray, values: np.ndarray, unit: str, top: int = 4) -> str:
    order = np.argsort(-np.abs(values))[:top]
    return "; ".join(describe(feature_names[i], float(x[i]), float(values[i]), unit) for i in order)


def mean_abs(values: np.ndarray, names: list[str]) -> dict[str, float]:
    m = np.abs(values).mean(axis=0)
    return {names[i]: float(m[i]) for i in np.argsort(-m)}


def pick_examples(labels: list[str], proba: np.ndarray) -> dict[str, int]:
    """TEST row indices: the most confident correct Strong and Not, a Possible near the middle of the Possible
    scores, and the most confident wrong call (a false positive or a false negative at 0.5)."""
    lab = np.array(labels)
    out: dict[str, int] = {}
    s = np.where(lab == "strong")[0]
    out["strong"] = int(s[np.argmax(proba[s])])
    p = np.where(lab == "possible")[0]
    out["possible"] = int(p[np.argmin(np.abs(proba[p] - np.median(proba[p])))])
    n = np.where(lab == "not")[0]
    out["not"] = int(n[np.argmin(proba[n])])
    wrong = np.where(((lab == "not") & (proba >= 0.5)) | ((lab != "not") & (proba < 0.5)))[0]
    if len(wrong):
        out["error"] = int(wrong[np.argmax(np.abs(proba[wrong] - (lab[wrong] != "not")))])
    return out


# ------------------------------------------------------------------ plots
def _plain_names(names: list[str]) -> list[str]:
    from ml.features import PLAIN

    return [(PLAIN.get(n) or CATEGORY_PLAIN.get(n) or n) for n in names]


def make_plots(out: Path, key: str, title: str, values: np.ndarray, base: float, X: np.ndarray, names: list[str],
               examples: dict[str, int] | None, xlabel: str) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import shap

    plain = _plain_names(names)
    exp = shap.Explanation(values=values, base_values=np.full(len(values), base), data=X, feature_names=plain)
    written = []

    def save(fig, name):
        fig.suptitle(title, fontsize=12)
        fig.savefig(out / name, dpi=130, bbox_inches="tight")
        plt.close(fig)
        written.append(name)

    plt.figure(figsize=(8, 5))
    shap.plots.bar(exp, show=False, max_display=13)
    save(plt.gcf(), f"{key}_importance.png")
    plt.figure(figsize=(8, 5))
    shap.plots.beeswarm(exp, show=False, max_display=13)
    plt.xlabel(xlabel)
    save(plt.gcf(), f"{key}_beeswarm.png")
    for label, i in (examples or {}).items():
        plt.figure(figsize=(8, 5))
        shap.plots.waterfall(exp[i], show=False, max_display=8)
        save(plt.gcf(), f"{key}_example_{label}.png")
    return written


# ------------------------------------------------------------------ the whole run
def category_scores(pairs) -> np.ndarray:
    """Category scores of the shipped weighted formula (0..1, NaN when unknown), one row per pair of `pairs`
    (an evals.model_zoo.Pairs), in the same order, columns = CATEGORY_WEIGHTS."""
    from ml.fixture_views import REFERENCE_NOW, posting_views, profile_view, source_id_to_view_id
    from ml.scorers import WeightedScorer

    to_view = source_id_to_view_id()
    views = {v.id: v for v in posting_views()}
    scorer = WeightedScorer(REFERENCE_NOW)
    profiles: dict[str, object] = {}
    rows = []
    for user, sid in zip(pairs.user, pairs.posting, strict=True):
        profile = profiles.setdefault(user, profile_view(user))
        _, _, cats = scorer.breakdown(profile, views[to_view[sid]], with_direction=False)
        rows.append([np.nan if cats.get(c) is None else cats[c] for c in CATEGORY_WEIGHTS])
    return np.array(rows, dtype=float)


def impute(C_dev: np.ndarray, C_test: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fill unknown categories with the DEV mean of that category (an all-unknown column becomes 0)."""
    known = ~np.isnan(C_dev)
    mean = np.where(known.any(axis=0), np.nansum(C_dev, axis=0) / np.maximum(known.sum(axis=0), 1), 0.0)
    return np.where(np.isnan(C_dev), mean, C_dev), np.where(np.isnan(C_test), mean, C_test)


def run(out: Path) -> dict:
    """Fit on DEV, explain TEST, write plots + tables + examples to `out`; returns the summary dict."""
    from sklearn.metrics import average_precision_score

    from evals.model_zoo import featurize
    from evals.train_human import human_rows
    from ml.features import FEATURE_NAMES

    out.mkdir(parents=True, exist_ok=True)
    dev, test = featurize(human_rows("dev")), featurize(human_rows("test"))
    y_dev, y_test = positive(dev.label), positive(test.label)
    models = fit_models(dev.X, y_dev)
    summary: dict = {"n_dev": len(y_dev), "n_test": len(y_test), "features": FEATURE_NAMES, "models": {}}
    importance: dict[str, dict[str, float]] = {}
    examples_md = []

    ex: dict[str, int] = {}  # chosen once, on the random forest, so every model explains the same TEST pairs

    def add(key, title, values, base, X, names, unit, proba, checks):
        if not ex:
            ex.update(pick_examples(test.label, proba))
        files = make_plots(out, key, title, values, base, X, names, ex, f"SHAP value ({unit})")
        importance[key] = mean_abs(values, names)
        summary["models"][key] = {"unit": unit, "base_value": base, "mean_abs_shap": importance[key],
                                  "test_pr_auc": float(average_precision_score(y_test, proba)),
                                  "examples": {k: {"row": i, "user": test.user[i], "posting": test.posting[i],
                                                   "true_label": test.label[i], "score": float(proba[i])}
                                               for k, i in ex.items()}, "plots": files, **checks}
        for k, i in ex.items():
            examples_md.append(
                f"### {title}: {k} (user `{test.user[i]}`, posting `{test.posting[i]}`, labelled {test.label[i]}, "
                f"score {proba[i]:.2f})\n\n{explain_in_words(names, X[i], values[i], unit)}.\n\n"
                f"![{k}]({key}_example_{k}.png)\n")

    rf_v, rf_b = tree_shap(models["random forest"], dev.X, test.X)
    p_rf = models["random forest"].predict_proba(test.X)[:, 1]
    add("random_forest", "Random forest", rf_v, rf_b, test.X, FEATURE_NAMES, "probability", p_rf,
        {"additivity_max_abs_error": check_additivity(rf_v, rf_b, p_rf)})

    lr = models["logistic regression"]
    lr_v, lr_b = linear_shap(lr, dev.X, test.X)
    d_lr = lr.decision_function(test.X)
    add("logistic_regression", "Logistic regression", lr_v, lr_b, test.X, FEATURE_NAMES, "log-odds",
        lr.predict_proba(test.X)[:, 1], {"additivity_max_abs_error": check_additivity(lr_v, lr_b, d_lr)})

    C_dev, C_test = impute(category_scores(dev), category_scores(test))
    cols = list(CATEGORY_WEIGHTS)
    fo = formula_shap(C_dev, C_test, cols)
    f, _ = formula_function(cols)
    fit = f(C_test)
    add("weighted_formula", "Weighted formula", fo["values"], fo["base"], C_test, cols, "fit", fit,
        {"additivity_max_abs_error": check_additivity(fo["values"], fo["base"], fit),
         "closed_form_vs_kernel_max_abs_diff": fo["max_abs_diff_vs_kernel"],
         "kernel_background": fo["kernel_background"], "weights": dict(zip(cols, fo["weights"].tolist(), strict=True))})

    (out / "mean_abs_shap.json").write_text(json.dumps(importance, indent=2), encoding="utf-8")
    names = sorted({n for d in importance.values() for n in d})
    lines = ["feature," + ",".join(importance)]
    lines += [n + "," + ",".join(f"{importance[k][n]:.4f}" if n in importance[k] else "" for k in importance)
              for n in names]
    (out / "mean_abs_shap.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "examples.md").write_text("# Example TEST predictions in plain words\n\n" + "\n".join(examples_md),
                                     encoding="utf-8")
    return summary


def main() -> None:
    from backend.app.config import REPO_ROOT

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "ml" / "reports" / "shap")
    summary = run(ap.parse_args().out)
    for key, m in summary["models"].items():
        top = list(m["mean_abs_shap"].items())[:3]
        print(key, "|", ", ".join(f"{n} {v:.3f}" for n, v in top), "| additivity err", m["additivity_max_abs_error"])


if __name__ == "__main__":
    main()
