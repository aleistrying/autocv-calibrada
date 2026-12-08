"""Draw the two result figures of docs/FINAL_REPORT.md from numbers already in the repo. No new runs.

    python -m evals.report_figures          # writes docs/figures/*.png (needs matplotlib, requirements-extras.txt)

1. scorer_comparison.png: experiment X01, 64 labelled synthetic pairs, nDCG@10 and PR-AUC per scorer. The run id is
   the "After" column of the "Run ID" row in ml/reports/scorer_comparison_report.md; the values come from that run
   in evals/history/runs.jsonl.
2. human_labels_dev_test.png: the team's human labels (#145), shipped vs DEV-calibrated thresholds on DEV and TEST.
   The four run ids are the "Evaluation Run IDs" table of ml/reports/matching_report.md; the values are the
   `feed_classes` rows of those runs in evals/history/runs.jsonl.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from backend.app.shared import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "evals" / "history" / "runs.jsonl"
SCORER_REPORT = ROOT / "ml" / "reports" / "scorer_comparison_report.md"
MATCHING_REPORT = ROOT / "ml" / "reports" / "matching_report.md"
OUT = ROOT / "docs" / "figures"

SCORERS = ["dense_cosine", "skill_coverage", "maxsim", "hybrid_rrf", "tfidf_cosine", "bm25", "jaccard", "weighted"]
BLUE, ORANGE, GREY, INK, INK2 = "#257de0", "#f47230", "#9c9c9c", "#191919", "#666666"


def x01_run_id() -> str:
    """The X01 run after Lili's scorer fixes: the second id on the report's "Run ID" row."""
    for line in SCORER_REPORT.read_text(encoding="utf-8").splitlines():
        if line.startswith("| Run ID"):
            return re.findall(r"`([^`]+)`", line)[1]
    raise SystemExit(f"no Run ID row in {SCORER_REPORT}")


def human_run_ids() -> dict[str, str]:
    """{"DEV baseline": id, "DEV calibrated": id, "TEST baseline": id, "TEST calibrated": id} from the report."""
    ids = {}
    for line in MATCHING_REPORT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| ((?:DEV|TEST) (?:baseline|calibrated)) \| (\S+)", line)
        if m:
            ids[m.group(1)] = m.group(2)
    if len(ids) != 4:
        raise SystemExit(f"expected 4 run ids in {MATCHING_REPORT}, found {ids}")
    return ids


@cache
def history() -> tuple[dict, ...]:
    return tuple(read_jsonl(HISTORY))


def metrics(run_id: str, variant: str) -> dict:
    for row in history():
        if row.get("run_id") == run_id and row.get("variant") == variant:
            return row["metrics"]
    raise SystemExit(f"run {run_id} has no {variant} row in {HISTORY}")


def style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(GREY)
    ax.spines["bottom"].set_color(GREY)
    ax.tick_params(colors=INK2, labelsize=9)


def scorer_figure(plt) -> Path:
    run = x01_run_id()
    rows = {s: metrics(run, s) for s in SCORERS}
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.4), sharey=True)
    for ax, key, title in zip(axes, ("ndcg_at_10", "pr_auc"), ("nDCG@10", "PR-AUC"), strict=True):
        vals = [rows[s][key] for s in SCORERS]
        colors = [BLUE if s == "weighted" else (GREY if s == "dense_cosine" else "#84b9f3") for s in SCORERS]
        ax.hlines(range(len(SCORERS)), 0.84, vals, color="#e0e0e0", linewidth=2)
        ax.scatter(vals, range(len(SCORERS)), s=60, color=colors, zorder=3, edgecolors="white", linewidths=2)
        for i, v in enumerate(vals):
            ax.text(v + 0.003, i, f"{v:.3f}", va="center", fontsize=8, color=INK)
        ax.set_xlim(0.84, 1.0)
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        ax.grid(axis="x", color="#eeeeee")
        style(ax)
    axes[0].set_yticks(range(len(SCORERS)))
    axes[0].set_yticklabels([s + (" (baseline)" if s == "dense_cosine" else "") for s in SCORERS])
    fig.suptitle(f"X01: 8 scorers on 64 synthetic pairs (run {run})", fontsize=10, color=INK, x=0.02, ha="left")
    fig.tight_layout()
    path = OUT / "scorer_comparison.png"
    fig.savefig(path, dpi=200)
    return path


def human_figure(plt) -> Path:
    ids = human_run_ids()
    names = [("precision_strong", "Strong\nprecision"), ("recall_strong", "Strong\nrecall"), ("macro_f1", "Macro-F1")]
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.2), sharey=True)
    for ax, split in zip(axes, ("DEV", "TEST"), strict=True):
        shipped = metrics(ids[f"{split} baseline"], "feed_classes")
        calibrated = metrics(ids[f"{split} calibrated"], "feed_classes:calibrated")
        width = 0.36
        for offset, data, color, label in ((-width / 2, shipped, BLUE, "shipped thresholds"),
                                            (width / 2, calibrated, ORANGE, "calibrated on DEV")):
            xs = [i + offset for i in range(len(names))]
            vals = [data[k] for k, _ in names]
            ax.bar(xs, vals, width - 0.03, color=color, label=label)
            for x, v in zip(xs, vals, strict=True):
                ax.text(x, v + 0.02, f"{v:.3f}", ha="center", fontsize=8, color=INK)
        ax.set_xticks(range(len(names)))
        ax.set_xticklabels([n for _, n in names])
        ax.set_ylim(0, 1.05)
        n = int(shipped["n_strong"] + shipped["n_possible"] + shipped["n_not"])
        ax.set_title(f"{split} (n = {n} active pairs)", fontsize=10, color=INK, loc="left")
        ax.grid(axis="y", color="#eeeeee")
        ax.set_axisbelow(True)
        style(ax)
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout()
    path = OUT / "human_labels_dev_test.png"
    fig.savefig(path, dpi=200)
    return path


def main() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    OUT.mkdir(parents=True, exist_ok=True)
    for path in (scorer_figure(plt), human_figure(plt)):
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
