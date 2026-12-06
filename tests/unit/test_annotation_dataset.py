"""Test reproducibility and coverage of the human annotation dataset."""

import random
from collections import Counter

import pytest

from data.labels import generate_annotation_sheets as annotations
from data.labels import generate_pairs as sampling


@pytest.fixture
def pairs():
    """Generate evaluation pairs without writing files."""
    users = sampling.read_jsonl(
        sampling.LABELS_DIR / "users.jsonl"
    )
    postings = sampling.load_postings()

    return sampling.generate_pairs(users, postings)


def build_assignments(pairs):
    """Generate annotation assignments using a fixed seed."""
    rng = random.Random(annotations.RANDOM_SEED)

    primary = annotations.assign_primary_pairs(pairs, rng)
    secondary = annotations.assign_secondary_pairs(primary, rng)

    return primary, secondary


def test_pair_generation_is_reproducible(pairs):
    """The same inputs must produce the same 400 pairs."""
    users = sampling.read_jsonl(
        sampling.LABELS_DIR / "users.jsonl"
    )
    postings = sampling.load_postings()

    regenerated = sampling.generate_pairs(users, postings)

    assert len(pairs) == 400
    assert pairs == regenerated


def test_generated_pairs_match_committed_dataset(pairs):
    """Regeneration must preserve the committed evaluation pairs."""
    committed = annotations.read_csv(
        sampling.LABELS_DIR / "pairs_unlabelled.csv"
    )

    assert pairs == committed


def test_pair_ids_are_unique(pairs):
    """Every pair must have a unique identifier."""
    pair_ids = {pair["pair_id"] for pair in pairs}

    assert len(pair_ids) == 400


def test_candidate_posting_pairs_are_unique(pairs):
    """A candidate must not receive the same posting twice."""
    unique_pairs = {
        (pair["user"], pair["posting_source_id"])
        for pair in pairs
    }

    assert len(unique_pairs) == 400


def test_pairs_per_candidate(pairs):
    """Each of the 50 candidates must receive eight postings."""
    counts = Counter(pair["user"] for pair in pairs)

    assert len(counts) == 50
    assert set(counts.values()) == {8}


def test_sampling_categories_are_balanced(pairs):
    """Each sampling category must contain 100 pairs."""
    counts = Counter(
        pair["sampling_category"] for pair in pairs
    )

    assert counts == {
        "same_profession": 100,
        "related_profession": 100,
        "challenging": 100,
        "unrelated_profession": 100,
    }


def test_annotation_overlap(pairs):
    """Exactly 80 pairs must receive two independent assignments."""
    primary, secondary = build_assignments(pairs)

    counts = Counter(
        pair["pair_id"]
        for person in annotations.ANNOTATORS
        for pair in primary[person] + secondary[person]
    )

    assert len(counts) == 400
    assert sum(counts.values()) == 480
    assert Counter(counts.values()) == {1: 320, 2: 80}
    assert set(counts) == {pair["pair_id"] for pair in pairs}


def test_annotator_workload(pairs):
    """Each annotator must receive 80 primary and 16 secondary pairs."""
    primary, secondary = build_assignments(pairs)

    for person in annotations.ANNOTATORS:
        assert len(primary[person]) == 80
        assert len(secondary[person]) == 16

        assigned = primary[person] + secondary[person]

        assert len(assigned) == 96


def test_no_duplicate_assignments_per_annotator(pairs):
    """An annotator must never receive the same pair twice."""
    primary, secondary = build_assignments(pairs)

    for person in annotations.ANNOTATORS:
        assigned = primary[person] + secondary[person]

        pair_ids = [pair["pair_id"] for pair in assigned]

        assert len(pair_ids) == len(set(pair_ids))


def test_annotation_assignments_are_reproducible(pairs):
    """Repeated assignment generation must produce identical results."""
    first_primary, first_secondary = build_assignments(pairs)
    second_primary, second_secondary = build_assignments(pairs)

    assert first_primary == second_primary
    assert first_secondary == second_secondary