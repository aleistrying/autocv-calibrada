"""Generate diagnostic plots for the frozen matching evaluation."""

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    average_precision_score,
    precision_recall_curve,
)

from evals.calibrate_human import OUTPUT as RESULTS
from evals.history import load_runs

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "ml" / "reports" / "figures"

SCORER_NAMES = {
    "weighted": "Weighted",
    "tfidf_cosine": "TF-IDF cosine",
    "dense_cosine": "Dense cosine",
    "skill_coverage": "Skill coverage",
    "maxsim": "MaxSim",
    "jaccard": "Jaccard",
    "hybrid_rrf": "Hybrid RRF",
    "bm25": "BM25",
}

CLASSES = ["strong", "possible", "not"]


def plot_confusion_matrices():
    datasets = {
        "DEV baseline": "dev_baseline_predictions.csv",
        "DEV calibrated": "dev_best_predictions.csv",
        "TEST baseline": "test_baseline_predictions.csv",
        "TEST calibrated": "test_final_predictions.csv",
    }

    fig, axes = plt.subplots(2, 2, figsize=(11, 9))

    for ax, (title, filename) in zip(
        axes.flat,
        datasets.items(),
        strict=True,
    ):
        df = pd.read_csv(RESULTS / filename)

        ConfusionMatrixDisplay.from_predictions(
            df["actual"],
            df["predicted"],
            labels=CLASSES,
            cmap="Blues",
            colorbar=False,
            ax=ax,
        )

        ax.set_title(f"{title} (n={len(df)})")

    fig.tight_layout()
    fig.savefig(
        FIGURES / "human_confusion_matrices.png",
        dpi=180,
        bbox_inches="tight",
    )
    plt.close(fig)


def plot_precision_recall():
    datasets = {
        "DEV": "dev_best_predictions.csv",
        "TEST": "test_final_predictions.csv",
    }

    fig, ax = plt.subplots(figsize=(8, 5))

    for split, filename in datasets.items():
        df = pd.read_csv(RESULTS / filename)

        truth = (df["actual"] != "not").astype(int)

        precision, recall, _ = precision_recall_curve(
            truth,
            df["fit"],
        )

        ap = average_precision_score(
            truth,
            df["fit"],
        )

        ax.step(
            recall,
            precision,
            where="post",
            label=f"{split} raw fit (AP={ap:.3f})",
        )

    ax.set(
        xlabel="Recall",
        ylabel="Precision",
        title="Relevant vs. irrelevant — raw weighted fit",
        xlim=(0, 1.02),
        ylim=(0, 1.02),
    )

    ax.legend()
    ax.grid(alpha=0.2)

    fig.tight_layout()
    fig.savefig(
        FIGURES / "human_precision_recall.png",
        dpi=180,
        bbox_inches="tight",
    )
    plt.close(fig)


def latest_pr_auc(split):
    """PR-AUC of each scorer in the latest recorded matching run on labels_human.csv:<split>."""

    runs = [
        run
        for run in load_runs("matching")
        if run.dataset == f"labels_human.csv:{split}"
        and run.variant in SCORER_NAMES
    ]

    latest = {}

    for run in sorted(runs, key=lambda item: item.created_at):
        latest[run.variant] = run.metrics["pr_auc"]

    return {SCORER_NAMES[variant]: value for variant, value in latest.items()}


def plot_scorer_comparison():
    scores = pd.DataFrame(
        {
            "DEV": latest_pr_auc("dev"),
            "TEST": latest_pr_auc("test"),
        }
    )

    ax = scores.sort_values("TEST").plot.barh(
        figsize=(9, 6),
    )

    ax.set(
        xlabel="PR-AUC",
        title="Scorer comparison — human-labelled evaluation",
        xlim=(0, 1),
    )

    ax.grid(axis="x", alpha=0.2)

    fig = ax.get_figure()
    fig.tight_layout()
    fig.savefig(
        FIGURES / "human_scorer_comparison.png",
        dpi=180,
        bbox_inches="tight",
    )
    plt.close(fig)


def plot_profession_errors():
    df = pd.read_csv(
        RESULTS / "test_final_predictions.csv"
    )

    df["error"] = df["actual"] != df["predicted"]

    df["false_exclusion"] = (
        (df["actual"] != "not")
        & (df["eligibility"] == "FAIL")
    )

    df["relevant"] = df["actual"] != "not"

    summary = df.groupby("profession").agg(
        pairs=("pair_id", "count"),
        errors=("error", "sum"),
        relevant=("relevant", "sum"),
        false_exclusions=("false_exclusion", "sum"),
    )

    summary["error_rate"] = (
        summary["errors"] / summary["pairs"]
    )

    summary["false_exclusion_rate"] = (
        summary["false_exclusions"]
        / summary["relevant"].replace(0, float("nan"))
    )

    summary.to_csv(
        RESULTS / "test_profession_errors.csv",
        lineterminator="\n",
    )

    print("\nTEST ERRORS BY PROFESSION")
    print(summary.to_string())

    ax = summary["error_rate"].sort_values().plot.barh(
        figsize=(9, 6),
    )

    ax.set(
        xlabel="Classification error rate",
        title="TEST classification errors by candidate profession",
        xlim=(0, 1),
    )

    ax.grid(axis="x", alpha=0.2)

    fig = ax.get_figure()
    fig.tight_layout()
    fig.savefig(
        FIGURES / "human_profession_errors.png",
        dpi=180,
        bbox_inches="tight",
    )
    plt.close(fig)


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)

    plot_confusion_matrices()
    plot_precision_recall()
    plot_scorer_comparison()
    plot_profession_errors()

    print(f"\nFigures saved to: {FIGURES}")


if __name__ == "__main__":
    main()