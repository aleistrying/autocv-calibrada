"""Generate blind human annotation sheets."""

import csv
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LABELS_DIR = ROOT / "data" / "labels"
FIXTURES_DIR = ROOT / "data" / "fixtures"
CV_DIR = LABELS_DIR / "cvs"
SHEETS_DIR = LABELS_DIR / "annotation_sheets"

ANNOTATORS = [
    "alejandro",
    "carlos",
    "lili",
    "brayan",
    "david"
]

RANDOM_SEED = 42

PRIMARY_PER_PERSON = 80
SECONDARY_PER_PERSON = 16
EXPECTED_PAIRS = 400

def read_csv(file_path):
    """Read records from a CSV file."""

    with open(file_path, encoding="utf-8") as file:
        return list(csv.DictReader(file))

def read_jsonl(file_path):
    """Read records from a JSON Lines file."""

    records = []

    with open(file_path, encoding="utf-8") as file:

        for line in file:

            if line.strip():
                records.append(json.loads(line))

    return records

def assign_primary_pairs(pairs, rng):
    """Distribute primary pairs equally across annotators."""

    assignments = {
        person: []
        for person in ANNOTATORS
    }

    categories = [
        "same_profession",
        "related_profession",
        "challenging",
        "unrelated_profession"
    ]

    for category in categories:

        category_pairs = [
            pair for pair in pairs
            if pair["sampling_category"] == category
        ]

        rng.shuffle(category_pairs)

        for index, pair in enumerate(category_pairs):

            person = ANNOTATORS[index % len(ANNOTATORS)]

            assignments[person].append(pair)

    return assignments

def assign_secondary_pairs(primary, rng):
    """Assign overlapping pairs for independent annotation."""

    secondary = {
        person: []
        for person in ANNOTATORS
    }

    categories = [
        "same_profession",
        "related_profession",
        "challenging",
        "unrelated_profession"
    ]

    for index, person in enumerate(ANNOTATORS):

        next_person = ANNOTATORS[
            (index + 1) % len(ANNOTATORS)
        ]

        for category in categories:

            available = [
                pair for pair in primary[person]
                if pair["sampling_category"] == category
            ]

            selected = rng.sample(available, 4)

            secondary[next_person].extend(selected)

    return secondary

def validate_assignments(primary, secondary, pairs):
    """Validate annotation coverage and overlap."""

    all_pair_ids = []

    for person in ANNOTATORS:

        assert len(primary[person]) == PRIMARY_PER_PERSON

        assert len(secondary[person]) == SECONDARY_PER_PERSON

        assigned = primary[person] + secondary[person]

        pair_ids = [
            pair["pair_id"]
            for pair in assigned
        ]

        assert len(pair_ids) == 96

        assert len(set(pair_ids)) == 96, (
            f"Duplicate assignment for {person}"
        )

        all_pair_ids.extend(pair_ids)

    pair_counts = Counter(all_pair_ids)

    expected_ids = {
        pair["pair_id"]
        for pair in pairs
    }

    assert len(all_pair_ids) == 480

    assert len(pair_counts) == EXPECTED_PAIRS

    assert set(pair_counts) == expected_ids

    distribution = Counter(pair_counts.values())

    assert distribution == {1: 320, 2: 80}

    print("Assignment validation passed.")

    return distribution

def build_annotation_row(pair, users, postings):
    """Build a blind annotation row with candidate and job evidence."""

    user = users[pair["user"]]
    posting = postings[pair["posting_source_id"]]

    cv_path = CV_DIR / f'{pair["user"]}.txt'

    cv_text = cv_path.read_text(encoding="utf-8")

    return {
        "pair_id": pair["pair_id"],
        "user": pair["user"],
        "candidate_cv": cv_text,
        "candidate_preferences": json.dumps(
            user["preferences"],
            ensure_ascii=False,
            indent=2
        ),
        "posting_source_id": posting["source_id"],
        "job_title": posting["title"],
        "job_location": posting["location_text"],
        "work_mode": posting["work_mode"],
        "job_description": posting["description"],
        "requirements": json.dumps(
            posting["requirements"],
            ensure_ascii=False,
            indent=2
        ),
        "label": "",
        "justification": ""
    }

def write_csv(file_path, records):
    """Write annotation records to a CSV file."""

    with open(
        file_path,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(records[0].keys())
        )

        writer.writeheader()
        writer.writerows(records)

def generate_sheets(primary, secondary, users, postings, rng):
    """Generate one blind annotation sheet per annotator."""

    SHEETS_DIR.mkdir(parents=True, exist_ok=True)

    for person in ANNOTATORS:

        assigned_pairs = (
            primary[person] + secondary[person]
        )

        # Hide the distinction between primary and secondary pairs
        rng.shuffle(assigned_pairs)

        rows = []

        for pair in assigned_pairs:

            row = build_annotation_row(
                pair,
                users,
                postings
            )

            rows.append(row)

        file_path = SHEETS_DIR / f"{person}.csv"

        # Avoid overwriting existing annotations
        if file_path.exists():
            raise FileExistsError(
                f"Annotation sheet already exists: {file_path}"
            )

        write_csv(file_path, rows)

        print(f"Created {person}.csv: {len(rows)} pairs")

def save_assignments(primary, secondary):
    """Save the internal annotation assignment registry."""

    records = []

    for person in ANNOTATORS:

        for pair in primary[person]:

            records.append({
                "pair_id": pair["pair_id"],
                "labeller": person,
                "assignment_type": "primary"
            })

        for pair in secondary[person]:

            records.append({
                "pair_id": pair["pair_id"],
                "labeller": person,
                "assignment_type": "secondary"
            })

    write_csv(
        LABELS_DIR / "annotation_assignments.csv",
        records
    )

    print("Assignment registry saved.")

def main():
    """Generate and validate blind annotation sheets."""

    pairs = read_csv(
        LABELS_DIR / "pairs_unlabelled.csv"
    )

    users = {
        user["key"]: user
        for user in read_jsonl(
            LABELS_DIR / "users.jsonl"
        )
    }

    postings = {
        posting["source_id"]: posting
        for posting in read_jsonl(
            FIXTURES_DIR / "postings.jsonl"
        )
    }

    rng = random.Random(RANDOM_SEED)

    primary = assign_primary_pairs(pairs, rng)

    secondary = assign_secondary_pairs(primary, rng)

    distribution = validate_assignments(
        primary,
        secondary,
        pairs
    )

    # Check all output paths before writing any files
    output_paths = [
        SHEETS_DIR / f"{person}.csv"
        for person in ANNOTATORS
    ]

    output_paths.append(
        LABELS_DIR / "annotation_assignments.csv"
    )

    for path in output_paths:
        if path.exists():
            raise FileExistsError(
                f"Output already exists: {path}"
            )

    print("\nGenerating annotation sheets:")

    generate_sheets(
        primary,
        secondary,
        users,
        postings,
        rng
    )

    save_assignments(primary, secondary)

    print("\nGeneration completed.")
    print("Unique pairs:", len(pairs))
    print("Single-labelled assignments:", distribution[1])
    print("Double-labelled assignments:", distribution[2])
    print("Total assigned annotations:", 480)


if __name__ == "__main__":
    main()