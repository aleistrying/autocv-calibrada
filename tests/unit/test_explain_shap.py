"""evals/explain_shap on a tiny synthetic sample: additivity, the formula's closed form, example picking."""

import numpy as np
import pytest

pytest.importorskip("shap")

from ml import explain_shap as ex  # noqa: E402

NAMES = ["skill_coverage", "jaccard", "tfidf_cosine", "bm25", "dense_cosine", "maxsim", "hybrid_rrf", "weighted",
         "coverage", "n_unknown_gates", "has_fail_gate", "no_must_skills", "salary_known"]


def sample(n=60, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.random((n, len(NAMES)))
    y = (X[:, 0] + 0.3 * X[:, 7] + 0.1 * rng.standard_normal(n) > 0.6).astype(int)
    return X, y


def test_both_models_add_up_to_their_output():
    X, y = sample()
    models = ex.fit_models(X[:40], y[:40])
    rf_v, rf_b = ex.tree_shap(models["random forest"], X[:40], X[40:])
    assert rf_v.shape == (20, len(NAMES))
    assert ex.check_additivity(rf_v, rf_b, models["random forest"].predict_proba(X[40:])[:, 1]) < 5e-3
    lr = models["logistic regression"]
    lr_v, lr_b = ex.linear_shap(lr, X[:40], X[40:])
    assert ex.check_additivity(lr_v, lr_b, lr.decision_function(X[40:])) < 1e-9


def test_formula_contribution_is_weight_times_deviation_from_the_mean():
    rng = np.random.default_rng(1)
    cols = list(ex.CATEGORY_WEIGHTS)
    C = rng.random((40, len(cols)))
    out = ex.formula_shap(C[:25], C[25:], cols, kernel_background=10)
    f, w = ex.formula_function(cols)
    assert w.sum() == pytest.approx(1.0)
    assert out["max_abs_diff_vs_kernel"] < 1e-9
    assert out["values"] == pytest.approx(w * (C[25:] - C[:25].mean(axis=0)))
    assert ex.check_additivity(out["values"], out["base"], f(C[25:])) < 1e-9


def test_impute_fills_unknown_with_the_dev_mean():
    dev = np.array([[1.0, np.nan], [0.0, np.nan]])
    d, t = ex.impute(dev, np.array([[np.nan, 0.5]]))
    assert t[0, 0] == 0.5 and t[0, 1] == 0.5  # unknown -> DEV mean of that column
    assert d[0, 1] == 0.0 and not np.isnan(d).any()  # an all-unknown column becomes 0


def test_pick_examples_and_words():
    labels = ["strong", "possible", "not", "not", "strong"]
    proba = np.array([0.9, 0.6, 0.1, 0.8, 0.3])
    got = ex.pick_examples(labels, proba)
    assert got["strong"] == 0 and got["not"] == 2 and got["possible"] == 1
    assert got["error"] == 3  # the Not scored 0.8 is the most confident wrong call
    text = ex.explain_in_words(["has_fail_gate", "skill_coverage"], np.array([1.0, 0.5]), np.array([-0.2, 0.1]), "p")
    assert text.startswith("a requirement failed (-0.20 p)") and "must-have skills you have = 0.50" in text
