"""Generate candidate-posting pairs for blind human evaluation."""

import csv
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LABELS_DIR = ROOT / "data" / "labels"
FIXTURES_DIR = ROOT / "data" / "fixtures"

RANDOM_SEED = 42
PAIRS_PER_PROFILE = 8
EXPECTED_PAIRS = 400

def read_jsonl(file_path):
    """Read records from a JSON Lines file."""

    records = []

    with open(file_path, encoding="utf-8") as file:

        for line in file:

            if line.strip():
                records.append(json.loads(line))

    return records

def load_postings():
    """Load job postings without marked duplicates."""

    postings = read_jsonl(
        FIXTURES_DIR / "postings.jsonl"
    )

    unique_postings = []

    for posting in postings:

        if not posting.get("duplicate_of"):
            unique_postings.append(posting)

    return unique_postings

RELATED_PROFESSIONS = {
    "software": [
        "data", "cybersecurity"
    ],
    "data": [
        "software", "accounting", "insurance"
    ],
    "cybersecurity": [
        "software", "insurance"
    ],
    "mechanical": [
        "architecture", "trades"
    ],
    "architecture": [
        "mechanical", "trades"
    ],
    "insurance": [
        "accounting", "data", "cybersecurity"
    ],
    "legal": [
        "insurance", "data"
    ],
    "nursing": [
        "data"
    ],
    "accounting": [
        "insurance", "data"
    ],
    "trades": [
        "mechanical", "architecture"
    ]
}

def is_challenging(posting):
    """Identify postings with potentially restrictive requirements."""

    requirements = posting["requirements"]

    return (
        bool(requirements.get("licences_required"))
        or bool(requirements.get("languages_required"))
        or bool(requirements.get("work_authorization_text"))
        or requirements.get("education_min") in ["master", "phd"]
        or (requirements.get("years_experience_min") or 0) >= 5
    )

def select_postings(user, postings, rng):
    """Select eight different postings for one candidate."""

    profession = user["key"].rsplit("_", 1)[0]

    related = RELATED_PROFESSIONS[profession]

    selected = []
    selected_ids = set()

    def select_group(candidates, category):

        available = [
            posting for posting in candidates
            if posting["source_id"] not in selected_ids
        ]

        chosen = rng.sample(available, 2)

        for posting in chosen:

            selected.append((posting, category))
            selected_ids.add(posting["source_id"])

    # Same profession
    same = [
        posting for posting in postings
        if posting["profession"] == profession
    ]

    select_group(same, "same_profession")

    # Related professions
    related_postings = [
        posting for posting in postings
        if posting["profession"] in related
    ]

    select_group(related_postings, "related_profession")

    # Challenging requirements
    challenging = [
        posting for posting in postings
        if is_challenging(posting)
    ]

    select_group(challenging, "challenging")

    # Unrelated professions
    unrelated = [
        posting for posting in postings
        if posting["profession"] != profession
        and posting["profession"] not in related
    ]

    select_group(unrelated, "unrelated_profession")

    return selected

def generate_pairs(users, postings):
    """Generate reproducible candidate-posting pairs."""

    rng = random.Random(RANDOM_SEED)

    pairs = []

    for user in sorted(users, key=lambda u: u["key"]):

        selected = select_postings(
            user,
            postings,
            rng
        )

        for posting, category in selected:

            pair = {
                "pair_id": f"pair_{len(pairs) + 1:03d}",
                "user": user["key"],
                "posting_source_id": posting["source_id"],
                "profession": posting["profession"],
                "sampling_category": category
            }

            pairs.append(pair)

    return pairs

def validate_pairs(pairs, users):
    """Validate the generated evaluation dataset."""

    assert len(pairs) == EXPECTED_PAIRS, \
        "Expected 400 pairs"

    # Validate unique candidate-posting combinations
    unique_pairs = {
        (pair["user"], pair["posting_source_id"])
        for pair in pairs
    }

    assert len(unique_pairs) == len(pairs), \
        "Duplicate pairs found"

    # Validate pairs per candidate
    user_counts = Counter(
        pair["user"] for pair in pairs
    )

    expected_users = {
        user["key"] for user in users
    }

    assert set(user_counts) == expected_users, \
        "Missing or unexpected users"

    for user, count in user_counts.items():

        assert count == PAIRS_PER_PROFILE, \
            f"Incorrect pair count for {user}"

    # Validate sampling distribution
    category_counts = Counter(
        pair["sampling_category"] for pair in pairs
    )

    expected_categories = {
        "same_profession",
        "related_profession",
        "challenging",
        "unrelated_profession"
    }

    assert set(category_counts) == expected_categories, \
        "Missing or unexpected categories"

    for category, count in category_counts.items():

        assert count == 100, \
            f"Incorrect count for {category}"

    print("Pair validation passed.")

def write_csv(file_path, records):
    """Save records to a CSV file."""

    with open(
        file_path,
        "w",
        encoding="utf-8",
        newline=""
    ) as file:

        # "\n", not csv's default "\r\n": the committed file has LF endings, so a rerun that changes nothing
        # leaves `git status` clean.
        writer = csv.DictWriter(
            file,
            fieldnames=list(records[0].keys()),
            lineterminator="\n",
        )

        writer.writeheader()
        writer.writerows(records)

def main():
    """Generate and validate human evaluation pairs."""

    users = read_jsonl(
        LABELS_DIR / "users.jsonl"
    )

    postings = load_postings()

    pairs = generate_pairs(users, postings)

    validate_pairs(pairs, users)

    write_csv(
        LABELS_DIR / "pairs_unlabelled.csv",
        pairs
    )

    print("\nGeneration completed.")
    print("Total users:", len(users))
    print("Unique postings:", len(postings))
    print("Total pairs:", len(pairs))

    print("\nPairs by sampling category:")

    category_counts = Counter(
        pair["sampling_category"] for pair in pairs
    )

    for category, count in category_counts.items():
        print(category, count)

    print("\nPairs by posting profession:")

    profession_counts = Counter(
        pair["profession"] for pair in pairs
    )

    for profession, count in profession_counts.items():
        print(profession, count)

    print("\nUnique postings represented:", len({
        pair["posting_source_id"]
        for pair in pairs
    }))


if __name__ == "__main__":
    main()