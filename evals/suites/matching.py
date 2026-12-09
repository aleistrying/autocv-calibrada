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
Variants "rerank:rules" and "rerank:ai": the jobs the feed would show (no FAIL gate, strong or possible), in the
feed's rules order and after the AI re-rank of the top RERANK_TOP_N (ai/rerank.py), on the same labels. Same jobs,
same labels, only the order differs. "rerank_passing:*" does the same on every job with no FAIL gate (weak
included): what the feed shows is small on these labels, so this is the view where the order can differ.
With the fake provider (CI) the "AI" is a deterministic skill-and-title rule,
so these numbers test the plumbing; real-model numbers come from the search3 experiment (docs/EXPERIMENTS.md).
"""

from __future__ import annotations

import csv
import hashlib
from collections import defaultdict
from pathlib import Path

from backend.app.config import REPO_ROOT, get_settings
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


def rerank_metrics(ranked: list, labels: dict) -> dict[str, float]:
    """Order metrics of one ranked list of MatchResults against {posting id: label}."""
    gains = [GAIN[labels[m.posting_id]] for m in ranked]
    rel = [g > 0 for g in gains]
    return {"precision_at_5": precision_at_k(rel, 5), "precision_at_10": precision_at_k(rel, 10),
            "ndcg_at_10": ndcg_at_k(gains, 10), "mrr": mrr(rel)}


def rerank_user(profile, views: dict, results: list, labels: dict, shown_only: bool = True
                ) -> tuple[dict, dict, int, int]:
    """(rules metrics, AI metrics, jobs judged, judge failures) for one user's labelled jobs: the feed-visible ones
    (shown_only) or every one with no FAIL gate."""
    from ai.rerank import ai_order, judge, profile_summary
    from backend.app.config import get_settings

    shown = [m for m in results if m.eligibility != "FAIL"
             and (m.fit_label in ("strong", "possible") or not shown_only)]
    shown.sort(key=lambda m: (m.fit_label != "strong", -m.fit))  # the feed's "fit" sort (services/jobs.py)
    top_n = get_settings().RERANK_TOP_N
    head, tail = shown[:top_n], shown[top_n:]
    summary = profile_summary(profile)
    verdicts = {m.posting_id: judge(summary, views[m.posting_id]) for m in head}
    scores = {pid: v.score for pid, v in verdicts.items() if v is not None}
    by_id = {m.posting_id: m for m in head}
    ai = [by_id[i] for i in ai_order([m.posting_id for m in head], scores)] + tail
    failures = sum(v is None for v in verdicts.values())
    return rerank_metrics(shown, labels), rerank_metrics(ai, labels), len(head), failures

LABELS = REPO_ROOT / "data" / "labels" / "labels_sample.csv"
GAIN = {"strong": 2.0, "possible": 1.0, "not": 0.0}
CLASSES = ["strong", "possible", "not"]


def load_labels(path: Path) -> list[dict]:
    """Rows of a labels CSV with `user`, `posting_source_id` and `label` (strong / possible / not); other columns
    are kept. One row per (user, posting): a double-annotated file must be adjudicated first, so a repeated pair
    is an error instead of a silent "last row wins"."""
    with open(path, encoding="utf-8-sig", newline="") as f:  # -sig: Excel's "CSV UTF-8" starts with a BOM
        reader = csv.DictReader(f)
        rows = list(reader)
        columns = set(reader.fieldnames or [])
    missing = {"user", "posting_source_id", "label"} - columns
    if missing:
        raise ValueError(f"{path.name}: missing column(s) {sorted(missing)}")
    if not rows:
        raise ValueError(f"{path.name}: no label rows under the header")
    for r in rows:  # " Strong " typed in a sheet is "strong"
        r["label"] = (r["label"] or "").strip().lower()
    bad = sorted({r["label"] for r in rows} - set(CLASSES))
    if bad:
        raise ValueError(f"{path.name}: labels must be one of {CLASSES}, found {bad}")
    seen: dict[tuple[str, str], int] = defaultdict(int)
    for r in rows:
        seen[(r["user"], r["posting_source_id"])] += 1
    repeated = sorted(k for k, n in seen.items() if n > 1)
    if repeated:
        raise ValueError(f"{path.name}: {len(repeated)} pair(s) labelled more than once, e.g. {repeated[0]}; "
                         "keep one adjudicated label per pair")
    return rows


def posting_halves() -> dict[str, str]:
    """{posting source id: "dev" | "test"} for every fixture posting. Within each profession the postings are
    ordered by a hash of their source id and alternate dev, test, dev, ... So the split is fixed, every pair of
    one posting lands on the same side (tuning on dev never sees a test posting, docs/briefs/lili.md item 4),
    and each profession has postings on both sides."""
    by_profession: dict[str, list[str]] = defaultdict(list)
    for p in fixture_postings():
        by_profession[p["profession"]].append(p["source_id"])
    halves = {}
    for ids in by_profession.values():
        for i, sid in enumerate(sorted(ids, key=lambda x: hashlib.sha256(x.encode()).hexdigest())):
            halves[sid] = "dev" if i % 2 == 0 else "test"
    return halves


def split_rows(rows: list[dict], part: str) -> list[dict]:
    """All rows ("all"), or only the pairs whose posting is on the dev or the test side."""
    if part == "all":
        return rows
    if part not in ("dev", "test"):
        raise ValueError(f"MATCHING_SPLIT must be all, dev or test, not {part!r}")
    halves = posting_halves()
    return [r for r in rows if halves.get(r["posting_source_id"]) == part]


def labels_source() -> tuple[Path, str]:
    """(labels file, split) from MATCHING_LABELS / MATCHING_SPLIT; empty MATCHING_LABELS = labels_sample.csv."""
    s = get_settings()
    return (s.path(s.MATCHING_LABELS) if s.MATCHING_LABELS else LABELS), s.MATCHING_SPLIT


def shown_class(eligibility: str, fit_label: str) -> str:
    """The label a user sees for a pair: a FAIL gate hides the job and "weak" is not recommended, so both are "not"."""
    return fit_label if eligibility != "FAIL" and fit_label in ("strong", "possible") else "not"


def decision_report(prefix: str, y_true: list[int], y_pred: list[int]) -> dict[str, float]:
    """Accuracy, macro-F1 and the majority baseline of a yes/no decision (positive-class P/R/F1 are kept apart)."""
    rep = class_report(["yes" if y else "no" for y in y_true], ["yes" if y else "no" for y in y_pred],
                       labels=["yes", "no"])
    return {f"{prefix}{k}": rep[k] for k in ("n_yes", "n_no", "accuracy", "macro_f1", "majority_accuracy",
                                            "majority_macro_f1")}


def run(run_id: str, labels_path: Path | None = None, split: str | None = None) -> list:
    """Score each labelled user's postings and return one EvalRun per scorer, plus feed_threshold, feed_classes,
    rerank (rules vs AI order) and gates variants.

    Ranking metrics are computed per user and averaged; a FAIL gate pushes a posting to the bottom. pr_auc is pooled
    over all pairs. Rerank calls the configured LLM judge.
    """
    default_path, default_split = labels_source()
    labels_path = Path(labels_path or default_path)
    split = split or default_split
    labels = split_rows(load_labels(labels_path), split)
    dataset = labels_path.name if split == "all" else f"{labels_path.name}:{split}"
    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views() if v.status == "active"}
    profession = {i: p["profession"] for i, p in enumerate(fixture_postings(), start=1)}
    per_scorer: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    pooled: dict[str, tuple[list[int], list[float]]] = defaultdict(lambda: ([], []))
    excluded: dict[str, list[int]] = defaultdict(list)
    n_pairs = 0
    decisions: dict[str, list[int]] = defaultdict(list)
    rerank: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    judged: dict[str, int] = defaultdict(int)
    failures: dict[str, int] = defaultdict(int)
    for user in sorted({r["user"] for r in labels}):
        user_labels = {id_map[r["posting_source_id"]]: r["label"] for r in labels
                       if r["user"] == user and id_map.get(r["posting_source_id"]) in views}
        cands = [views[i] for i in user_labels]
        if not cands:  # every labelled posting of this user is closed or a duplicate
            continue
        results = score_many(profile_view(user), cands, REFERENCE_NOW, active="weighted")
        n_pairs += len(results)
        for pool, shown_only in (("rerank", True), ("rerank_passing", False)):
            rules_m, ai_m, n_judged, n_failed = rerank_user(profile_view(user), views, results, user_labels,
                                                            shown_only)
            judged[pool] += n_judged
            failures[pool] += n_failed
            for order, metrics in (("rules", rules_m), ("ai", ai_m)):
                for k, v in metrics.items():
                    rerank[f"{pool}:{order}"][k].append(v)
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
        runs.append(make_run("matching", scorer, dataset, h, n_pairs, values, run_id, note))
    sp, sr, sf = binary_prf(decisions["true_strong"], decisions["pred_strong"])
    vp, vr, vf = binary_prf(decisions["true_shown"], decisions["pred_shown"])
    runs.append(make_run("matching", "feed_threshold", dataset, h, n_pairs,
                         {"strong_precision": sp, "strong_recall": sr, "strong_f1": sf,
                          "shown_precision": vp, "shown_recall": vr, "shown_f1": vf,
                          **decision_report("strong_", decisions["true_strong"], decisions["pred_strong"]),
                          **decision_report("shown_", decisions["true_shown"], decisions["pred_shown"])}, run_id,
                         "decisions of the weighted scorer at its thresholds, FAIL gates hidden"))
    runs.append(make_run("matching", "feed_classes", dataset, h, n_pairs,
                         class_report(decisions["true_class"], decisions["pred_class"], labels=CLASSES), run_id,
                         "label shown by the feed (weak or FAIL = not) vs the rubric label"))
    for variant, metrics in rerank.items():
        pool = variant.split(":")[0]
        values = {k: sum(v) / len(v) for k, v in metrics.items()}
        values |= {"judged": float(judged[pool]), "judge_failures": float(failures[pool])}
        which = "feed-visible" if pool == "rerank" else "gate-passing (weak included)"
        runs.append(make_run("matching", variant, dataset, h, judged[pool], values, run_id,
                             f"{which} labelled jobs; same jobs and labels, only the order differs; the AI is the "
                             "configured provider (fake in CI: a skill-and-title rule, not a model)"))
    all_ex = [x for xs in excluded.values() for x in xs]
    gate_metrics = {"false_exclusion_rate": sum(all_ex) / len(all_ex) if all_ex else 0.0}
    gate_metrics |= {f"false_exclusion_{p}": sum(x) / len(x) for p, x in sorted(excluded.items())}
    gate_metrics |= decision_report("fail_vs_not_", decisions["true_not"], decisions["pred_fail"])
    runs.append(make_run("matching", "gates", dataset, h, len(all_ex), gate_metrics, run_id,
                         "n = relevant pairs (strong/possible); false_exclusion_* is the share blocked by a FAIL "
                         f"gate; fail_vs_not_* is the gate decision on all {n_pairs} pairs"))
    return runs
