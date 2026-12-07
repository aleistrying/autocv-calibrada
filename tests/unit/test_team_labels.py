"""The matching suite can read the team's blind labels: annotation profiles, one label per pair, and a
dev/test split by posting with no posting on both sides. The labels used here are plumbing values written by
the test, not human labels."""

import csv
from collections import defaultdict

import pytest

from backend.app.config import REPO_ROOT, get_settings
from evals.suites import matching
from ml.fixture_views import fixture_postings, profile_view

PAIRS = REPO_ROOT / "data" / "labels" / "pairs_unlabelled.csv"


def _write(path, rows, fields=("user", "posting_source_id", "label")):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(fields))
        w.writeheader()
        w.writerows(rows)
    return path


def test_split_has_no_posting_on_both_sides_and_covers_every_posting():
    halves = matching.posting_halves()
    assert set(halves) == {p["source_id"] for p in fixture_postings()}
    assert set(halves.values()) == {"dev", "test"}
    rows = [{"user": "u", "posting_source_id": sid, "label": "not"} for sid in halves]
    dev, test = matching.split_rows(rows, "dev"), matching.split_rows(rows, "test")
    assert {r["posting_source_id"] for r in dev}.isdisjoint({r["posting_source_id"] for r in test})
    assert len(dev) + len(test) == len(rows)


def test_every_profession_has_postings_on_both_sides():
    sides = defaultdict(set)
    halves = matching.posting_halves()
    for p in fixture_postings():
        sides[p["profession"]].add(halves[p["source_id"]])
    multi = [prof for prof in sides if sum(q["profession"] == prof for q in fixture_postings()) > 1]
    assert all(sides[prof] == {"dev", "test"} for prof in multi)


def test_split_is_fixed():
    assert matching.posting_halves() == matching.posting_halves()


def test_unknown_split_is_refused():
    with pytest.raises(ValueError, match="MATCHING_SPLIT"):
        matching.split_rows([], "train")


def test_a_pair_labelled_twice_must_be_adjudicated_first(tmp_path):
    path = _write(tmp_path / "l.csv", [{"user": "data_01", "posting_source_id": "fx-001", "label": "strong"},
                                       {"user": "data_01", "posting_source_id": "fx-001", "label": "not"}])
    with pytest.raises(ValueError, match="more than once"):
        matching.load_labels(path)


def test_labels_outside_the_rubric_and_missing_columns_are_refused(tmp_path):
    with pytest.raises(ValueError, match="labels must be one of"):
        matching.load_labels(_write(tmp_path / "a.csv", [{"user": "x", "posting_source_id": "fx-001",
                                                            "label": "maybe"}]))
    with pytest.raises(ValueError, match="missing column"):
        matching.load_labels(_write(tmp_path / "b.csv", [{"user": "x", "posting_source_id": "fx-001"}],
                                    fields=("user", "posting_source_id")))


def test_annotation_profiles_load_next_to_ana_and_ben():
    assert profile_view("ana").user_id == 1 and profile_view("ben").user_id == 2
    p = profile_view("data_01")
    assert p.user_id > 100 and p.facts and "Data Analyst" in p.target_titles
    with pytest.raises(KeyError, match="unknown profile"):
        profile_view("nobody_99")


def test_suite_runs_on_annotation_pairs_and_on_one_split(tmp_path, monkeypatch):
    with open(PAIRS, encoding="utf-8") as f:
        pairs = list(csv.DictReader(f))[:24]
    cycle = ["strong", "possible", "not"]
    rows = [{"user": r["user"], "posting_source_id": r["posting_source_id"], "label": cycle[i % 3]}
            for i, r in enumerate(pairs)]
    path = _write(tmp_path / "team.csv", rows)
    monkeypatch.setenv("MATCHING_LABELS", str(path))
    get_settings.cache_clear()
    try:
        everything = {r.variant: r for r in matching.run("t-all")}
        dev = {r.variant: r for r in matching.run("t-dev", split="dev")}
    finally:
        get_settings.cache_clear()
    assert everything["weighted"].dataset == "team.csv"
    assert dev["weighted"].dataset == "team.csv:dev"
    assert 0 < dev["weighted"].n < everything["weighted"].n <= len(rows)


def test_labels_saved_by_excel_or_sheets_with_a_bom_and_padded_labels_are_read(tmp_path):
    """Excel's "CSV UTF-8" starts the file with a byte-order mark, which hid the `user` column; a label typed as
    " Strong " was refused. Found in the backend review of Dec 7."""
    path = tmp_path / "labels.csv"
    path.write_text("﻿user,posting_source_id,label\r\nana,fx-001, Strong \r\nben,fx-002,not\r\n", encoding="utf-8")
    rows = matching.load_labels(path)
    assert [(r["user"], r["label"]) for r in rows] == [("ana", "strong"), ("ben", "not")]


def test_header_without_rows_says_the_file_is_empty(tmp_path):
    path = _write(tmp_path / "labels.csv", [])
    with pytest.raises(ValueError, match="no label rows"):
        matching.load_labels(path)
