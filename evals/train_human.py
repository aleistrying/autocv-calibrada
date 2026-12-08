"""Experiment X25: does a learned fit scorer gain from the team's human labels, or from rule-made examples?

    python -m evals.train_human                      # 10 seeds, writes evals/reports/X25.md
    python -m evals.train_human --seeds 0 1 2 --boot 500

An experiment only: nothing here changes ml/score.py, its weights, its thresholds or the shipped artifact.

Data
- Human labels: data/labels/labels_human.csv (PR #145, synthetic personas, labelled by the team), split exactly as
  evals/calibrate_human.py splits it (`prepare_split`, the posting-disjoint halves of
  evals/suites/matching.posting_halves): 189 active DEV pairs, 151 active TEST pairs.
- Rule-made pairs: evals/rules_labels.py, `label_source="rules"`, on DEV-side postings only (no TEST posting) and
  never on a pair a person labelled. They are training data, never an answer key.

Configurations, all scored on the human TEST pairs (and, out-of-fold, on the human DEV pairs)
(a) the weighted formula (no training); (b) learned on human DEV; (c) learned on rule-made pairs only (rubric
rules, and the formula's own labels as a control); (d) human DEV + rubric rule-made pairs, the rule rows weighted
0.1 / 0.3 / 1.0. Learned = a 3-class (strong / possible / not) random forest on the 13 features of
ml/features.py (the model zoo's settings); logistic regression is the second family. A model's ranking score is
P(strong) + 0.5 * P(possible), its label the most likely class; a FAIL gate is "not", as in the feed.

Metrics (evals/metrics.py and evals/model_zoo.py, the matching suite's definitions)
- nDCG@10 per user with FAIL last (gain strong 2, possible 1), averaged over users
- PR-AUC for Strong: P(strong) (the weighted fit for the formula) against the human "strong"
- Strong precision / recall of the label shown as strong, macro-F1 of the three shown labels
- false-exclusion rate: human strong/possible pairs blocked by a FAIL gate. Gates run before any scorer, so it is
  the same for every row; it is reported so nobody reads a gain as "fewer good jobs hidden".

Uncertainty: mean ± sd over seeds (model randomness), and a paired bootstrap over TEST users of the difference
from the formula (seed-averaged scores), because 151 pairs with 11 strong is small.
DEV numbers are out-of-fold: 5 folds by posting; a held-out fold's postings are removed from the human AND the
rule-made training rows of that fold.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import numpy as np
from sklearn.model_selection import GroupKFold

from backend.app.config import REPO_ROOT
from evals import model_zoo, rules_labels
from evals.calibrate_human import LABELS as HUMAN_LABELS
from evals.calibrate_human import prepare_split
from evals.history import dataset_hash, git_sha
from evals.metrics import binary_prf, kappa, pr_auc
from evals.suites.matching import load_labels, posting_halves
from evals.tracking import log_run

REPORT = REPO_ROOT / "evals" / "reports" / "X25.md"
FAMILIES = {"random forest": "random forest", "logistic": "logistic (live learned)"}  # name -> model_zoo key
RULE_WEIGHTS = (0.1, 0.3, 1.0)
METRICS = ["ndcg_at_10", "pr_auc_strong", "strong_precision", "strong_recall", "macro_f1", "false_exclusion_rate"]
FORMULA = "(a) weighted formula, no training"


def human_rows(part: str) -> list[dict]:
    """The active human-labelled rows of one side ("dev" / "test"), from Lili's own split code."""
    return [row for _, _, user_rows in prepare_split(part) for row in user_rows.values()]


def test_postings() -> set[str]:
    """Source ids of every posting on the TEST side of the split (closed and duplicate ones included)."""
    return {sid for sid, side in posting_halves().items() if side == "test"}


def rule_rows(rule_set: str) -> list[dict]:
    """Rule-made rows with no TEST posting and no pair a person labelled (DEV or TEST)."""
    labelled = {(r["user"], r["posting_source_id"]) for r in load_labels(HUMAN_LABELS)}
    return rules_labels.generate(rule_set, exclude_postings=test_postings(), exclude_pairs=labelled)


@dataclass
class Data:
    """Featurized pairs (every set scored against the whole active catalog, so their features compare)."""

    dev: model_zoo.Pairs
    test: model_zoo.Pairs
    rules: dict[str, model_zoo.Pairs]


def load_data() -> Data:
    return Data(dev=model_zoo.featurize(human_rows("dev"), catalog=True),
                test=model_zoo.featurize(human_rows("test"), catalog=True),
                rules={rs: model_zoo.featurize(rule_rows(rs), catalog=True) for rs in rules_labels.RULE_SETS})


def configs() -> dict[str, list[tuple[str, float]]]:
    """Name -> the training sets and their row weight ("human" = human DEV, else a rule set)."""
    out = {"(b) learned on human DEV": [("human", 1.0)],
           "(c) learned on rules (rubric)": [("rubric", 1.0)],
           "(c) learned on rules (formula labels, control)": [("formula", 1.0)]}
    for w in RULE_WEIGHTS:
        out[f"(d) human DEV + rules (rubric), rule weight {w:g}"] = [("human", 1.0), ("rubric", w)]
    return out


def _train_set(data: Data, parts: list[tuple[str, float]], drop: set[str]) -> tuple:
    """X, y, sample weights of the chosen sets, without the rows whose posting is in `drop`."""
    X, y, w = [], [], []
    for name, weight in parts:
        pairs = data.dev if name == "human" else data.rules[name]
        keep = [i for i, p in enumerate(pairs.posting) if p not in drop]
        X.append(pairs.X[keep])
        y += [pairs.label[i] for i in keep]
        w += [weight] * len(keep)
    return np.vstack(X), np.array(y), np.array(w)


def fit_predict(family: str, seed: int, X, y, w, X_new) -> np.ndarray:
    """P(not), P(possible), P(strong) for X_new (columns in model_zoo.CLASSES order)."""
    model = model_zoo.make_models(seed)[FAMILIES[family]]
    key = "clf__sample_weight" if hasattr(model, "steps") else "sample_weight"
    model.fit(X, y, **{key: w})
    proba = model.predict_proba(X_new)
    return np.column_stack([proba[:, list(model.classes_).index(c)] if c in model.classes_
                            else np.zeros(len(X_new)) for c in model_zoo.CLASSES])


def dev_folds(data: Data, k: int = 5) -> list[tuple[np.ndarray, set[str]]]:
    """(held-out DEV row indices, their postings) for k folds grouped by posting."""
    groups = np.array(data.dev.posting)
    return [(held, set(groups[held])) for _, held in GroupKFold(n_splits=k).split(data.dev.X, groups=groups)]


def predict(data: Data, parts, family: str, seed: int, side: str) -> np.ndarray:
    """Class probabilities for the human pairs of one side: TEST from a model on every chosen row, DEV
    out-of-fold."""
    if side == "test":
        return fit_predict(family, seed, *_train_set(data, parts, set()), data.test.X)
    proba = np.zeros((len(data.dev.label), len(model_zoo.CLASSES)))
    for held, postings in dev_folds(data):
        proba[held] = fit_predict(family, seed, *_train_set(data, parts, postings), data.dev.X[held])
    return proba


def score_metrics(rank: np.ndarray, strong: np.ndarray, shown: list[str], pairs: model_zoo.Pairs) -> dict:
    """The X25 metrics of one set of scores on one side's human pairs."""
    shown = ["not" if f else s for s, f in zip(shown, pairs.fail, strict=True)]
    true_strong = [int(x == "strong") for x in pairs.label]
    sp, sr, _ = binary_prf(true_strong, [int(x == "strong") for x in shown])
    relevant = [f for f, x in zip(pairs.fail, pairs.label, strict=True) if x != "not"]
    return {"ndcg_at_10": model_zoo.ranking_metrics(rank, pairs)["ndcg_at_10"],
            "pr_auc_strong": pr_auc(true_strong, strong.tolist()), "strong_precision": sp, "strong_recall": sr,
            "macro_f1": model_zoo.label_metrics(shown, pairs)["label_macro_f1"],
            "false_exclusion_rate": float(np.mean(relevant)) if relevant else 0.0,
            "called_strong": float(sum(x == "strong" for x in shown))}


def proba_metrics(proba: np.ndarray, pairs: model_zoo.Pairs) -> dict:
    """Ranking score P(strong) + 0.5 P(possible), label = the most likely class."""
    strong, possible = proba[:, 2], proba[:, 1]
    labels = [model_zoo.CLASSES[i] for i in proba.argmax(axis=1)]
    return score_metrics(strong + 0.5 * possible, strong, labels, pairs)


def formula_metrics(pairs: model_zoo.Pairs) -> dict:
    return score_metrics(pairs.weighted_fit, pairs.weighted_fit, pairs.weighted_label, pairs)


def summarize(name: str, per_seed: list[dict]) -> dict:
    row = {"config": name}
    for m in [*METRICS, "called_strong"]:
        values = [r[m] for r in per_seed]
        row[m], row[f"{m}_std"] = float(np.mean(values)), float(np.std(values))
    return row


def paired_bootstrap(pairs: model_zoo.Pairs, rank: np.ndarray, strong: np.ndarray, n: int, seed: int = 0) -> dict:
    """95% interval of (candidate - formula) for nDCG@10 and PR-AUC Strong, resampling TEST users."""
    users = sorted(set(pairs.user))
    rows_of = {u: [i for i, x in enumerate(pairs.user) if x == u] for u in users}
    rng = np.random.default_rng(seed)
    base_rank, base_strong = pairs.weighted_fit, pairs.weighted_fit
    deltas = {"ndcg_at_10": [], "pr_auc_strong": []}
    for _ in range(n):
        draws = [(u, j) for j, u in enumerate(rng.choice(users, len(users)))]
        idx = [i for u, _ in draws for i in rows_of[u]]
        # a user drawn twice counts as two users, so per-user metrics keep the copies apart
        sub = model_zoo.Pairs(pairs.X[idx], [pairs.label[i] for i in idx],
                              [f"{u}#{j}" for u, j in draws for _ in rows_of[u]], pairs.fail[idx],
                              pairs.weighted_fit[idx], [])
        truth = [int(pairs.label[i] == "strong") for i in idx]
        deltas["ndcg_at_10"].append(model_zoo.ranking_metrics(rank[idx], sub)["ndcg_at_10"]
                                    - model_zoo.ranking_metrics(base_rank[idx], sub)["ndcg_at_10"])
        if sum(truth):
            deltas["pr_auc_strong"].append(pr_auc(truth, strong[idx].tolist())
                                           - pr_auc(truth, base_strong[idx].tolist()))
    return {m: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) for m, v in deltas.items()}


def run(seeds: tuple[int, ...] = tuple(range(10)), boot: int = 2000) -> dict:
    """Every configuration x family x seed. Returns {"rows": {side: [summary rows]}, "boot": ..., "counts": ...}."""
    data = load_data()
    rows = {"test": [summarize(FORMULA, [formula_metrics(data.test)])],
            "dev": [summarize(FORMULA, [formula_metrics(data.dev)])]}
    boot_rows = {}
    for family in FAMILIES:
        for name, parts in configs().items():
            label = f"{name} [{family}]"
            for side, pairs in (("test", data.test), ("dev", data.dev)):
                probas = [predict(data, parts, family, s, side) for s in seeds]
                rows[side].append(summarize(label, [proba_metrics(p, pairs) for p in probas]))
                if side == "test" and boot:
                    mean = np.mean(probas, axis=0)
                    boot_rows[label] = paired_bootstrap(pairs, mean[:, 2] + 0.5 * mean[:, 1], mean[:, 2], boot)
    counts = {"dev": _counts(data.dev), "test": _counts(data.test),
              **{f"rules:{k}": _counts(v) for k, v in data.rules.items()},
              "rules_postings": len(set(data.rules["rubric"].posting)),
              "rules_test_posting_overlap": len(set(data.rules["rubric"].posting) & test_postings())}
    agreement = {side: rules_vs_human(pairs) for side, pairs in (("dev", data.dev), ("test", data.test))}
    return {"rows": rows, "boot": boot_rows, "counts": counts, "agreement": agreement, "seeds": list(seeds),
            "n_boot": boot}


def rules_vs_human(pairs: model_zoo.Pairs) -> dict:
    """How far the rule labels are from the people's, on human pairs (a diagnostic: never used for training)."""
    out = {}
    for rule_set in rules_labels.RULE_SETS:
        made = {(r["user"], r["posting_source_id"]): r["label"]
                for r in rules_labels.label_pairs(rule_set, list(zip(pairs.user, pairs.posting, strict=True)))}
        pred = [made[k] for k in zip(pairs.user, pairs.posting, strict=True)]
        sp, sr, _ = binary_prf([int(x == "strong") for x in pairs.label], [int(x == "strong") for x in pred])
        out[rule_set] = {"kappa": kappa(pairs.label, pred), "strong_precision": sp, "strong_recall": sr,
                         **model_zoo.label_metrics(pred, pairs)}
    return out


def _counts(pairs: model_zoo.Pairs) -> dict:
    return {"n": len(pairs.label), **{c: pairs.label.count(c) for c in model_zoo.CLASSES}}


def to_markdown(result: dict) -> str:
    c = result["counts"]
    lines = [f"X25 on `labels_human.csv` (posting-disjoint split of evals/calibrate_human.py). Seeds "
             f"{result['seeds']}, paired bootstrap {result['n_boot']} draws over TEST users. git {git_sha() or '?'}.",
             "", "| set | pairs | strong | possible | not |", "|---|---:|---:|---:|---:|"]
    for k in ("dev", "test", "rules:rubric", "rules:formula"):
        lines.append(f"| {k} | {c[k]['n']} | {c[k]['strong']} | {c[k]['possible']} | {c[k]['not']} |")
    lines.append(f"\nRule-made pairs use {c['rules_postings']} DEV postings; overlap with TEST postings: "
                 f"{c['rules_test_posting_overlap']}.")
    lines += ["", "How close are the rule labels to the people's, on the human pairs (diagnostic only):", "",
              "| rules | side | Cohen's kappa | macro-F1 | strong precision | strong recall |",
              "|---|---|---:|---:|---:|---:|"]
    for side, by_rule in result["agreement"].items():
        for rule_set, a in by_rule.items():
            lines.append(f"| {rule_set} | {side} | {a['kappa']:.3f} | {a['label_macro_f1']:.3f} | "
                         f"{a['strong_precision']:.3f} | {a['strong_recall']:.3f} |")
    for side in ("test", "dev"):
        title = "TEST (151 human pairs)" if side == "test" else "DEV (189 human pairs, out-of-fold by posting)"
        lines += ["", f"### {title}", "", "| config | " + " | ".join(METRICS) + " | called strong |",
                  "|---|" + "---:|" * (len(METRICS) + 1)]
        for r in result["rows"][side]:
            cells = [f"{r[m]:.3f}" + (f" ± {r[m + '_std']:.3f}" if r[m + "_std"] >= 0.0005 else "")
                     for m in [*METRICS, "called_strong"]]
            lines.append(f"| {r['config']} | " + " | ".join(cells) + " |")
    if result["boot"]:
        lines += ["", "### TEST: difference from the formula, 95% paired bootstrap interval", "",
                  "| config | Δ nDCG@10 | Δ PR-AUC Strong |", "|---|---:|---:|"]
        for name, b in result["boot"].items():
            lines.append(f"| {name} | [{b['ndcg_at_10'][0]:+.3f}, {b['ndcg_at_10'][1]:+.3f}] | "
                         f"[{b['pr_auc_strong'][0]:+.3f}, {b['pr_auc_strong'][1]:+.3f}] |")
    return "\n".join(lines) + "\n"


def log_to_mlflow(result: dict, table: str) -> int:
    """One run per configuration in "calibrada-x25-train-human" (TEST metrics, and DEV as dev.<metric>)."""
    params = {"labels": HUMAN_LABELS.name, "dataset_hash": dataset_hash(HUMAN_LABELS), "seeds": result["seeds"],
              "git_sha": git_sha() or "", "baseline": FORMULA}
    dev = {r["config"]: r for r in result["rows"]["dev"]}
    logged = 0
    for r in result["rows"]["test"]:
        metrics = {k: v for k, v in r.items() if k != "config"}
        metrics |= {f"dev.{k}": v for k, v in dev[r["config"]].items() if k != "config"}
        logged += log_run("calibrada-x25-train-human", r["config"], params | {"config": r["config"]}, metrics,
                          texts={"X25.md": table})
    return logged


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(10)))
    ap.add_argument("--boot", type=int, default=2000, help="paired bootstrap draws (0 = skip)")
    args = ap.parse_args()
    result = run(tuple(args.seeds), args.boot)
    table = to_markdown(result)
    print(table)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("# X25: learned fit scorer on human labels and rule-made examples\n\n" + table,
                      encoding="utf-8")
    print(f"written to {REPORT.relative_to(REPO_ROOT)}; MLflow runs logged: {log_to_mlflow(result, table)}")


if __name__ == "__main__":
    main()
