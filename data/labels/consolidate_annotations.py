"""Consolidate independent annotations into an evaluation dataset."""

import argparse
import csv
from collections import Counter, defaultdict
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

LABEL_ORDER = {
    "not": 0,
    "possible": 1,
    "strong": 2,
}

EXPECTED_DISAGREEMENTS = {
    "pair_009",
    "pair_028",
    "pair_155",
    "pair_170",
    "pair_250",
    "pair_347",
}


def read_csv(path):
    """Read a CSV file while supporting Excel's UTF-8 BOM."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def validate_annotation(row):
    """Validate the label and its supporting justification."""
    label = row["label"].strip().lower()

    if label not in LABEL_ORDER:
        raise ValueError(f"Invalid label: {row['pair_id']}")

    if not row["justification"].strip():
        raise ValueError(f"Missing justification: {row['pair_id']}")

    return label


def validate_content(original, completed):
    """Ensure annotation inputs were not modified."""
    fields = set(original) - {"label", "justification"}

    for field in fields:
        if original[field] != completed.get(field):
            raise ValueError(
                f"Content mismatch: {original['pair_id']} / {field}"
            )


def load_annotations(pairs):
    """Load and validate the original independent annotations."""
    registry = read_csv(ROOT / "annotation_assignments.csv")
    annotations = defaultdict(list)

    for annotator in ANNOTATORS:
        rows = read_csv(COMPLETED / f"{annotator}.csv")

        originals = {
            row["pair_id"]: row
            for row in read_csv(
                ROOT / "annotation_sheets" / f"{annotator}.csv"
            )
        }

        expected = {
            row["pair_id"]
            for row in registry
            if row["labeller"] == annotator
        }

        received = {row["pair_id"] for row in rows}

        if (
            len(rows) != 96
            or len(received) != len(rows)
            or received != expected
            or received != set(originals)
        ):
            raise ValueError(
                f"Invalid annotation assignments: {annotator}"
            )

        for row in rows:
            pair_id = row["pair_id"]
            pair = pairs[pair_id]

            validate_content(originals[pair_id], row)

            for field in ("user", "posting_source_id"):
                if row[field] != pair[field]:
                    raise ValueError(
                        f"Pair metadata mismatch: {pair_id}"
                    )

            annotations[pair_id].append({
                "labeller": annotator,
                "label": validate_annotation(row),
                "row": row,
            })

    return annotations


def load_adjudications(annotations):
    """Validate the six independent adjudication decisions."""
    rows = read_csv(
        COMPLETED / "adjudication_alejandro.csv"
    )

    received = {row["pair_id"] for row in rows}

    if len(rows) != 6 or received != EXPECTED_DISAGREEMENTS:
        raise ValueError("Unexpected adjudication pairs")

    adjudications = {}

    for row in rows:
        pair_id = row["pair_id"]
        original_votes = annotations[pair_id]

        if any(
            vote["labeller"] == "alejandro"
            for vote in original_votes
        ):
            raise ValueError(
                f"Adjudicator already labelled {pair_id}"
            )

        for vote in original_votes:
            validate_content(vote["row"], row)

        adjudications[pair_id] = validate_annotation(row)

    return adjudications

def load_compact_decisions(pairs):
    """Reconstruct annotations from compact evidence."""
    rows = read_csv(ROOT / "annotation_decisions.csv")
    annotations = defaultdict(list)
    adjudications = {}
    seen = set()

    if len(rows) != 486:
        raise ValueError("Expected 486 annotation decisions")

    for row in rows:
        pair_id = row["pair_id"]
        labeller = row["labeller"]
        annotation_type = row["annotation_type"]
        label = validate_annotation(row)

        if pair_id not in pairs:
            raise ValueError(f"Unknown pair: {pair_id}")

        if labeller not in ANNOTATORS:
            raise ValueError(f"Unknown labeller: {labeller}")

        key = (pair_id, labeller)

        if key in seen:
            raise ValueError(f"Duplicate decision: {key}")

        seen.add(key)

        if annotation_type == "original":
            annotations[pair_id].append({
                "labeller": labeller,
                "label": label,
            })

        elif annotation_type == "adjudication":
            if labeller != "alejandro":
                raise ValueError("Unexpected adjudicator")

            if pair_id in adjudications:
                raise ValueError(
                    f"Duplicate adjudication: {pair_id}"
                )

            adjudications[pair_id] = label

        else:
            raise ValueError(
                f"Invalid annotation type: {annotation_type}"
            )

    if set(adjudications) != EXPECTED_DISAGREEMENTS:
        raise ValueError("Unexpected adjudication set")

    counts = Counter(
        vote["labeller"]
        for votes in annotations.values()
        for vote in votes
    )

    if counts != {name: 96 for name in ANNOTATORS}:
        raise ValueError("Unexpected annotator counts")

    pair_counts = Counter(
        len(votes) for votes in annotations.values()
    )

    if pair_counts != {1: 320, 2: 80}:
        raise ValueError("Unexpected annotation coverage")

    for votes in annotations.values():
        votes.sort(key=lambda vote: vote["labeller"])

    return annotations, adjudications

def resolve_labels(labels, adjudication=None):
    """Resolve independent annotations using the adjudicator's final decision."""
    if len(labels) not in (1, 2):
        raise ValueError("Expected one or two original annotations")

    if any(label not in LABEL_ORDER for label in labels):
        raise ValueError("Invalid original label")

    if adjudication is not None and adjudication not in LABEL_ORDER:
        raise ValueError("Invalid adjudication label")

    if len(labels) == 1:
        if adjudication is not None:
            raise ValueError("Unexpected adjudication")

        return labels[0], "single"

    if labels[0] == labels[1]:
        if adjudication is not None:
            raise ValueError("Unexpected adjudication")

        return labels[0], "agreement"

    if adjudication is None:
        raise ValueError("Unresolved disagreement")

    return adjudication, "adjudication"


def main():
    """Generate the consolidated evaluation labels."""
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        choices=("original", "compact"),
        default="original",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "labels_human.csv",
    )

    args = parser.parse_args()

    pair_rows = read_csv(ROOT / "pairs_unlabelled.csv")
    pairs = {row["pair_id"]: row for row in pair_rows}

    if len(pair_rows) != 400 or len(pairs) != 400:
        raise ValueError("Expected 400 unique pairs")

    # Load annotations from the selected source.
    if args.source == "compact":
        annotations, adjudications = load_compact_decisions(pairs)
    else:
        annotations = load_annotations(pairs)
        adjudications = load_adjudications(annotations)

    if set(annotations) != set(pairs):
        raise ValueError("Incomplete annotation coverage")

    original_count = sum(
        len(votes) for votes in annotations.values()
    )

    if original_count != 480:
        raise ValueError("Expected 480 original annotations")

    disagreements = {
        pair_id
        for pair_id, votes in annotations.items()
        if len({vote["label"] for vote in votes}) > 1
    }

    if disagreements != EXPECTED_DISAGREEMENTS:
        raise ValueError("Unexpected disagreement set")

    output = []

    for pair_id, pair in sorted(pairs.items()):
        votes = annotations[pair_id]

        labels = [vote["label"] for vote in votes]
        labellers = [vote["labeller"] for vote in votes]

        if pair_id in adjudications:
            labels.append(adjudications[pair_id])
            labellers.append("alejandro")

        final_label, method = resolve_labels(
            [vote["label"] for vote in votes],
            adjudication=adjudications.get(pair_id),
        )

        output.append({
            "pair_id": pair_id,
            "user": pair["user"],
            "posting_source_id": pair["posting_source_id"],
            "profession": pair["profession"],
            "sampling_category": pair["sampling_category"],
            "label": final_label,
            "labeller": "|".join(labellers),
            "annotation_count": len(labels),
            "original_labels": "|".join(
                vote["label"] for vote in votes
            ),
            "adjudication_label": adjudications.get(pair_id, ""),
            "resolution_method": method,
        })

    methods = Counter(
        row["resolution_method"] for row in output
    )

    expected_methods = {
        "single": 320,
        "agreement": 74,
        "adjudication": 6,
    }

    if methods != expected_methods:
        raise ValueError("Unexpected resolution counts")

    destination = args.output

    with destination.open(
        "x", encoding="utf-8", newline=""
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(output[0]),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(output)

    print("HUMAN LABEL CONSOLIDATION")
    print("-" * 50)
    print(f"Source: {args.source}")
    print(f"Original annotations: {original_count}")
    print(f"Adjudications: {len(adjudications)}")
    print(f"Final pairs: {len(output)}")

    print("\nResolution methods:")
    for method, count in sorted(methods.items()):
        print(f"  {method}: {count}")

    print("\nFinal label distribution:")
    distribution = Counter(row["label"] for row in output)

    for label in LABEL_ORDER:
        count = distribution[label]
        percentage = count / len(output) * 100
        print(f"  {label}: {count} ({percentage:.2f}%)")

    print(f"\nSaved: {destination}")


if __name__ == "__main__":
    main()