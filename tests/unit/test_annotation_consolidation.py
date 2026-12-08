"""Tests for human annotation consolidation."""

import csv
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from data.labels.consolidate_annotations import (
    load_compact_decisions,
    resolve_labels,
    validate_annotation,
    validate_content,
)

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "data" / "labels" / "labels_human.csv"


@pytest.mark.parametrize("label", ["strong", "possible", "not"])
def test_single_annotation(label):
    assert resolve_labels([label]) == (label, "single")


@pytest.mark.parametrize("label", ["strong", "possible", "not"])
def test_full_agreement(label):
    assert resolve_labels([label, label]) == (label, "agreement")


@pytest.mark.parametrize(
    ("labels", "adjudication"),
    [
        (["strong", "not"], "possible"),
        (["strong", "not"], "strong"),
        (["strong", "not"], "not"),
        (["possible", "not"], "strong"),
        (["strong", "possible"], "not"),
        (["possible", "strong"], "possible"),
    ],
)
def test_adjudicator_final_decision(labels, adjudication):
    assert resolve_labels(
        labels,
        adjudication=adjudication,
    ) == (adjudication, "adjudication")


def test_unresolved_disagreement():
    with pytest.raises(ValueError, match="Unresolved"):
        resolve_labels(["strong", "not"])


@pytest.mark.parametrize(
    "labels",
    [
        ["strong"],
        ["possible", "possible"],
    ],
)
def test_unexpected_adjudication(labels):
    with pytest.raises(ValueError, match="Unexpected adjudication"):
        resolve_labels(labels, adjudication="not")


@pytest.mark.parametrize(
    "labels",
    [
        [],
        ["strong", "possible", "not"],
    ],
)
def test_invalid_annotation_count(labels):
    with pytest.raises(ValueError, match="Expected one or two"):
        resolve_labels(labels)


def test_invalid_adjudication_label():
    with pytest.raises(ValueError, match="Invalid adjudication label"):
        resolve_labels(
            ["strong", "not"],
            adjudication="invalid",
        )


def test_invalid_original_label():
    with pytest.raises(ValueError, match="Invalid original label"):
        resolve_labels(["invalid"])


def test_invalid_label():
    row = {
        "pair_id": "pair_test",
        "label": "invalid",
        "justification": "Example",
    }

    with pytest.raises(ValueError, match="Invalid label"):
        validate_annotation(row)


def test_missing_justification():
    row = {
        "pair_id": "pair_test",
        "label": "possible",
        "justification": "",
    }

    with pytest.raises(ValueError, match="Missing justification"):
        validate_annotation(row)


def test_annotation_fields_can_change():
    original = {
        "pair_id": "pair_test",
        "candidate_cv": "Original CV",
        "label": "",
        "justification": "",
    }

    completed = {
        **original,
        "label": "possible",
        "justification": "Relevant experience",
    }

    validate_content(original, completed)


def test_candidate_content_cannot_change():
    original = {
        "pair_id": "pair_test",
        "candidate_cv": "Original CV",
    }

    modified = {
        **original,
        "candidate_cv": "Modified CV",
    }

    with pytest.raises(ValueError, match="Content mismatch"):
        validate_content(original, modified)


@pytest.fixture
def human_labels():
    with LABELS.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_final_dataset_size(human_labels):
    assert len(human_labels) == 400


def test_unique_pair_ids(human_labels):
    assert len({row["pair_id"] for row in human_labels}) == 400


def test_unique_candidate_posting_pairs(human_labels):
    pairs = {
        (row["user"], row["posting_source_id"])
        for row in human_labels
    }

    assert len(pairs) == 400


def test_final_label_distribution(human_labels):
    counts = Counter(row["label"] for row in human_labels)

    assert counts == {
        "not": 337,
        "possible": 38,
        "strong": 25,
    }


def test_resolution_distribution(human_labels):
    counts = Counter(
        row["resolution_method"] for row in human_labels
    )

    assert counts == {
        "single": 320,
        "agreement": 74,
        "adjudication": 6,
    }


def test_total_annotation_decisions(human_labels):
    total = sum(
        int(row["annotation_count"]) for row in human_labels
    )

    assert total == 486


def test_pair_009_resolution(human_labels):
    row = next(
        row for row in human_labels
        if row["pair_id"] == "pair_009"
    )

    assert row["label"] == "possible"
    assert row["resolution_method"] == "adjudication"
    assert row["adjudication_label"] == "possible"
    assert row["annotation_count"] == "3"

DECISIONS = ROOT / "data" / "labels" / "annotation_decisions.csv"
PAIRS = ROOT / "data" / "labels" / "pairs_unlabelled.csv"
SCRIPT = ROOT / "data" / "labels" / "consolidate_annotations.py"


@pytest.fixture
def compact_decisions():
    with DECISIONS.open(
        encoding="utf-8-sig", newline=""
    ) as file:
        return list(csv.DictReader(file))


@pytest.fixture
def original_pairs():
    with PAIRS.open(
        encoding="utf-8-sig", newline=""
    ) as file:
        return {
            row["pair_id"]: row
            for row in csv.DictReader(file)
        }


def test_compact_decision_count(compact_decisions):
    assert len(compact_decisions) == 486


def test_compact_annotation_types(compact_decisions):
    counts = Counter(
        row["annotation_type"]
        for row in compact_decisions
    )

    assert counts == {
        "original": 480,
        "adjudication": 6,
    }


def test_compact_decisions_are_unique(compact_decisions):
    keys = {
        (row["pair_id"], row["labeller"])
        for row in compact_decisions
    }

    assert len(keys) == 486


def test_compact_decisions_reference_valid_pairs(
    compact_decisions, original_pairs
):
    assert all(
        row["pair_id"] in original_pairs
        for row in compact_decisions
    )


def test_compact_loader_coverage(original_pairs):
    annotations, adjudications = load_compact_decisions(
        original_pairs
    )

    assert len(annotations) == 400
    assert len(adjudications) == 6

    counts = Counter(
        len(votes) for votes in annotations.values()
    )

    assert counts == {
        1: 320,
        2: 80,
    }


def test_adjudicator_is_independent(original_pairs):
    annotations, adjudications = load_compact_decisions(
        original_pairs
    )

    for pair_id in adjudications:
        original_labellers = {
            vote["labeller"]
            for vote in annotations[pair_id]
        }

        assert "alejandro" not in original_labellers


def test_compact_reconstruction_is_identical(tmp_path):
    output = tmp_path / "labels_human_rebuilt.csv"

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--source",
            "compact",
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    assert "Final pairs: 400" in result.stdout
    assert output.read_bytes() == LABELS.read_bytes()

def test_all_adjudications_are_final(human_labels):
    adjudicated = [
        row
        for row in human_labels
        if row["resolution_method"] == "adjudication"
    ]

    assert len(adjudicated) == 6

    for row in adjudicated:
        assert row["label"] == row["adjudication_label"]
        assert row["annotation_count"] == "3"