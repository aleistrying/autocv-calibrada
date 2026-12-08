"""Export diagnostics for the frozen human-labelled TEST configuration."""

from evals.calibrate_human import (
    BASELINE,
    OUTPUT,
    calculate_metrics,
    evaluate_configuration,
    prepare_split,
    write_csv,
)

FROZEN_CONFIGURATION = (0.75, 0.75, 0.80, 0.25)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    prepared = prepare_split("test")

    final_predictions = evaluate_configuration(
        prepared,
        FROZEN_CONFIGURATION,
    )

    final_metrics = calculate_metrics(final_predictions)

    expected = {
        "n": 151,
        "strong_precision": 0.857,
        "strong_recall": 0.545,
        "macro_f1": 0.733,
        "accuracy": 0.907,
        "shown_precision": 0.947,
        "shown_recall": 0.667,
    }

    for name, value in expected.items():
        if round(final_metrics[name], 3) != value:
            raise ValueError(
                f"Official TEST metric mismatch: {name}"
            )

    write_csv(
        OUTPUT / "test_final_predictions.csv",
        final_predictions,
    )

    baseline_predictions = evaluate_configuration(
        prepared,
        BASELINE,
    )

    baseline_metrics = calculate_metrics(
        baseline_predictions
    )

    write_csv(
        OUTPUT / "test_baseline_predictions.csv",
        baseline_predictions,
    )

    write_csv(
        OUTPUT / "test_comparison.csv",
        [
            {"configuration": "baseline", **baseline_metrics},
            {"configuration": "calibrated", **final_metrics},
        ],
    )

    print("Official TEST parity: PASSED")

    print("\nTEST BASELINE")
    print(baseline_metrics)

    print("\nTEST CALIBRATED")
    print(final_metrics)

    print("\nFALSE STRONG PREDICTIONS")

    for row in sorted(
        final_predictions,
        key=lambda item: item["fit"],
        reverse=True,
    ):
        if (
            row["predicted"] == "strong"
            and row["actual"] != "strong"
        ):
            print(row)

    print(f"\nDiagnostics saved to: {OUTPUT}")


if __name__ == "__main__":
    main()