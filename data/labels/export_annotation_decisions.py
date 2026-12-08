"""Export compact annotation evidence for reproducibility."""

import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPLETED = ROOT / "completed_annotations"

ANNOTATORS = (
    "alejandro",
    "brayan",
    "carlos",
    "david",
    "lili",
)


def read_csv(path):
    """Read annotation records."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def main():
    """Export original and adjudication decisions."""
    decisions = []

    for annotator in ANNOTATORS:
        rows = read_csv(COMPLETED / f"{annotator}.csv")

        for row in rows:
            decisions.append({
                "pair_id": row["pair_id"],
                "labeller": annotator,
                "label": row["label"].strip().lower(),
                "justification": row["justification"].strip(),
                "annotation_type": "original",
            })

    rows = read_csv(
        COMPLETED / "adjudication_alejandro.csv"
    )

    for row in rows:
        decisions.append({
            "pair_id": row["pair_id"],
            "labeller": "alejandro",
            "label": row["label"].strip().lower(),
            "justification": row["justification"].strip(),
            "annotation_type": "adjudication",
        })

    counts = Counter(
        row["annotation_type"] for row in decisions
    )

    if counts != {"original": 480, "adjudication": 6}:
        raise ValueError("Unexpected annotation counts")

    keys = {
        (row["pair_id"], row["labeller"])
        for row in decisions
    }

    if len(keys) != 486:
        raise ValueError("Duplicate annotation decisions")

    decisions.sort(
        key=lambda row: (
            row["pair_id"],
            row["annotation_type"],
            row["labeller"],
        )
    )

    destination = ROOT / "annotation_decisions.csv"

    with destination.open(
        "x", encoding="utf-8", newline=""
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(decisions[0]),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(decisions)

    print(f"Original decisions: {counts['original']}")
    print(f"Adjudications: {counts['adjudication']}")
    print(f"Total decisions: {len(decisions)}")
    print(f"Saved: {destination}")


if __name__ == "__main__":
    main()