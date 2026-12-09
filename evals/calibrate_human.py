"""Calibrate deterministic matching parameters on human-labelled DEV pairs."""

from __future__ import annotations

import csv
from itertools import product
from pathlib import Path
from unittest.mock import patch

from evals.metrics import binary_prf, class_report
from evals.suites.matching import (
    CLASSES,
    load_labels,
    shown_class,
    split_rows,
)
from evals.tracking import log_run
from ml import score, scorers
from ml.fixture_views import (
    REFERENCE_NOW,
    posting_views,
    profile_view,
    source_id_to_view_id,
)

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "data" / "labels" / "labels_human.csv"

# Intermediate CSVs (predictions, the configuration grid); var/ is git-ignored.
OUTPUT = ROOT / "var" / "human-calibration"

LEVEL_2_GRID = [0.75, 0.85, 0.90, 1.00]
STRONG_THRESHOLD_GRID = [0.70, 0.75, 0.80]
STRONG_FLOOR_GRID = [0.70, 0.75, 0.80]
POSSIBLE_FLOOR_GRID = [0.1875, 0.20, 0.25]

MIN_STRONG_PRECISION = 0.80

# The shipped configuration, read from ml so it cannot drift: (level-2 weight, strong threshold, strong skill
# floor, possible skill floor), the same order as a grid configuration.
BASELINE = (scorers.LEVEL_WEIGHT[2], score.DEFAULT_THRESHOLDS["strong"], score.SKILL_FLOOR["strong"],
            score.SKILL_FLOOR["possible"])

def prepare_split(split="dev"):
    """Prepare active pairs using the posting-disjoint split."""

    if split not in {"dev", "test"}:
        raise ValueError("Expected dev or test split")

    rows = split_rows(load_labels(LABELS), split)

    id_map = source_id_to_view_id()

    views = {
        view.id: view
        for view in posting_views()
        if view.status == "active"
    }

    prepared = []

    for user in sorted({row["user"] for row in rows}):
        user_rows = {
            id_map[row["posting_source_id"]]: row
            for row in rows
            if row["user"] == user
            and id_map.get(row["posting_source_id"]) in views
        }

        if not user_rows:
            continue

        candidates = [
            views[posting_id]
            for posting_id in user_rows
        ]

        prepared.append(
            (
                profile_view(user),
                candidates,
                user_rows,
            )
        )

    total = sum(
        len(user_rows)
        for _, _, user_rows in prepared
    )

    expected = {"dev": 189, "test": 151}[split]

    if total != expected:
        raise ValueError(
            f"Expected {expected} active {split} pairs, found {total}"
        )

    return prepared

def evaluate_configuration(prepared, configuration):
    """Evaluate one configuration using the production matching pipeline."""

    (
        level_2,
        strong_threshold,
        strong_floor,
        possible_floor,
    ) = configuration

    predictions = []

    with (
        patch.dict(
            scorers.LEVEL_WEIGHT,
            {2: level_2},
        ),
        patch.dict(
            score.DEFAULT_THRESHOLDS,
            {"strong": strong_threshold},
        ),
        patch.dict(
            score.SKILL_FLOOR,
            {
                "strong": strong_floor,
                "possible": possible_floor,
            },
        ),
        patch.object(
            score,
            "load_learned",
            return_value=None,
        ),
    ):
        for profile, candidates, user_rows in prepared:
            results = score.score_many(
                profile,
                candidates,
                REFERENCE_NOW,
                active="weighted",
            )

            for result in results:
                row = user_rows[result.posting_id]

                predicted = shown_class(
                    result.eligibility,
                    result.fit_label,
                )

                predictions.append(
                    {
                        "pair_id": row["pair_id"],
                        "user": row["user"],
                        "posting_source_id": row["posting_source_id"],
                        "profession": row["profession"],
                        "actual": row["label"],
                        "predicted": predicted,
                        "fit": result.fit,
                        "eligibility": result.eligibility,
                        "missing_skills": " | ".join(
                            result.missing_skills
                        ),
                        "failed_gates": " | ".join(
                            gate.name
                            for gate in result.gates
                            if gate.status == "FAIL"
                        ),
                    }
                )

    return predictions

def calculate_metrics(predictions):
    """Calculate classification metrics against human relevance labels."""

    actual = [row["actual"] for row in predictions]
    predicted = [row["predicted"] for row in predictions]

    report = class_report(
        actual,
        predicted,
        labels=CLASSES,
    )

    sp, sr, sf = binary_prf(
        [int(label == "strong") for label in actual],
        [int(label == "strong") for label in predicted],
    )

    pp, pr, pf = binary_prf(
        [int(label == "possible") for label in actual],
        [int(label == "possible") for label in predicted],
    )

    vp, vr, vf = binary_prf(
        [int(label != "not") for label in actual],
        [int(label != "not") for label in predicted],
    )

    false_strong = sum(
        row["predicted"] == "strong"
        and row["actual"] != "strong"
        for row in predictions
    )

    irrelevant_strong = sum(
        row["predicted"] == "strong"
        and row["actual"] == "not"
        for row in predictions
    )

    return {
        "n": len(predictions),
        "accuracy": report["accuracy"],
        "macro_f1": report["macro_f1"],
        "strong_precision": sp,
        "strong_recall": sr,
        "strong_f1": sf,
        "possible_precision": pp,
        "possible_recall": pr,
        "possible_f1": pf,
        "shown_precision": vp,
        "shown_recall": vr,
        "shown_f1": vf,
        "false_strong": false_strong,
        "irrelevant_strong": irrelevant_strong,
    }

def validate_baseline(metrics):
    """Ensure the calibration pipeline reproduces the official DEV baseline."""

    expected = {
        "n": 189,
        "strong_precision": 0.692,
        "strong_recall": 0.643,
        "strong_f1": 0.667,
        "shown_precision": 0.870,
        "shown_recall": 0.606,
        "shown_f1": 0.714,
        "accuracy": 0.878,
        "macro_f1": 0.631,
    }

    for name, value in expected.items():
        actual = round(metrics[name], 3)

        if actual != value:
            raise ValueError(
                f"Baseline mismatch for {name}: "
                f"expected {value}, got {actual}"
            )

    print("Baseline parity: PASSED")

def parameter_distance(row):
    """Distance from the original configuration for tie-breaking."""

    return (
        abs(row["level_2"] - BASELINE[0])
        + abs(row["strong_threshold"] - BASELINE[1])
        + abs(row["strong_floor"] - BASELINE[2])
        + abs(row["possible_floor"] - BASELINE[3])
    )


def select_best(results):
    """Select configurations meeting the strong precision requirement."""

    eligible = [
        row
        for row in results
        if row["strong_precision"] >= MIN_STRONG_PRECISION
        and row["strong_recall"] > 0
    ]

    return sorted(
        eligible,
        key=lambda row: (
            -row["strong_recall"],
            -row["macro_f1"],
            row["irrelevant_strong"],
            -row["shown_recall"],
            parameter_distance(row),
        ),
    )

def write_csv(path, rows):
    """Write experiment results with reproducible line endings."""

    if not rows:
        return

    with path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0]),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    prepared = prepare_split("dev")

    baseline_predictions = evaluate_configuration(
        prepared,
        BASELINE,
    )

    baseline_metrics = calculate_metrics(
        baseline_predictions
    )

    validate_baseline(baseline_metrics)

    write_csv(
        OUTPUT / "dev_baseline_predictions.csv",
        baseline_predictions,
    )

    configurations = list(
        product(
            LEVEL_2_GRID,
            STRONG_THRESHOLD_GRID,
            STRONG_FLOOR_GRID,
            POSSIBLE_FLOOR_GRID,
        )
    )

    results = []

    for index, configuration in enumerate(
        configurations,
        start=1,
    ):
        predictions = evaluate_configuration(
            prepared,
            configuration,
        )

        metrics = calculate_metrics(predictions)

        result = {
            "level_2": configuration[0],
            "strong_threshold": configuration[1],
            "strong_floor": configuration[2],
            "possible_floor": configuration[3],
            **metrics,
        }

        results.append(result)

        print(
            f"[{index:03d}/{len(configurations)}] "
            f"config={configuration} "
            f"precision={metrics['strong_precision']:.3f} "
            f"recall={metrics['strong_recall']:.3f} "
            f"macro_f1={metrics['macro_f1']:.3f}",
            flush=True,
        )

    write_csv(
        OUTPUT / "dev_calibration_results.csv",
        results,
    )

    ranked = select_best(results)

    print("\nBASELINE")
    print(baseline_metrics)

    print(f"\nConfigurations evaluated: {len(results)}")
    print(f"Eligible configurations: {len(ranked)}")

    if not ranked:
        print(
            "No configuration met the strong precision target."
        )
        return

    write_csv(
        OUTPUT / "dev_calibration_ranked.csv",
        ranked,
    )

    print("\nTOP 10 CONFIGURATIONS")

    for index, row in enumerate(ranked[:10], start=1):
        print(f"{index}. {row}")

    best = ranked[0]

    best_configuration = (
        best["level_2"],
        best["strong_threshold"],
        best["strong_floor"],
        best["possible_floor"],
    )

    best_predictions = evaluate_configuration(
        prepared,
        best_configuration,
    )

    write_csv(
        OUTPUT / "dev_best_predictions.csv",
        best_predictions,
    )

    print("\nBEST DEV CONFIGURATION")
    print(best)
    log_run("calibrada-calibrate-human", "best-dev",
            {k: v for k, v in best.items() if not isinstance(v, int | float)} | {"configurations": len(results)},
            {k: v for k, v in best.items() if isinstance(v, int | float) and not isinstance(v, bool)})

    print(f"\nResults saved to: {OUTPUT}")


if __name__ == "__main__":
    main()