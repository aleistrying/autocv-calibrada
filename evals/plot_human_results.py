"""Generate diagnostic plots for the frozen matching evaluation."""

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    average_precision_score,
    precision_recall_curve,
)

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT.parent / "pr4-calibration-results"
FIGURES = ROOT / "ml" / "reports" / "figures"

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


def plot_scorer_comparison():
    scores = pd.DataFrame(
        {
            "DEV": [
                0.727, 0.700, 0.674, 0.651,
                0.648, 0.625, 0.493, 0.478,
            ],
            "TEST": [
                0.691, 0.590, 0.620, 0.656,
                0.656, 0.652, 0.344, 0.299,
            ],
        },
        index=[
            "Weighted",
            "TF-IDF cosine",
            "Dense cosine",
            "Skill coverage",
            "MaxSim",
            "Jaccard",
            "Hybrid RRF",
            "BM25",
        ],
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