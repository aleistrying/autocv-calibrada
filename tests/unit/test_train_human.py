"""X25: the human-label loader (evals/train_human.py) and the rule-made pair generator (evals/rules_labels.py)."""

from __future__ import annotations

import numpy as np
import pytest

from evals import model_zoo, rules_labels, train_human
from evals.calibrate_human import LABELS as HUMAN_LABELS
from evals.suites.matching import CLASSES, load_labels, posting_halves, split_rows
from ml.fixture_views import posting_views, source_id_to_view_id


@pytest.fixture(scope="module")
def rubric_rows() -> list[dict]:
    return train_human.rule_rows("rubric")


def test_loader_uses_the_same_posting_disjoint_split_as_calibrate_human():
    dev, test = train_human.human_rows("dev"), train_human.human_rows("test")
    assert (len(dev), len(test)) == (189, 151)  # the active pairs of ml/reports/matching_report.md
    halves = posting_halves()
    assert {halves[r["posting_source_id"]] for r in dev} == {"dev"}
    assert {halves[r["posting_source_id"]] for r in test} == {"test"}
    assert not {r["posting_source_id"] for r in dev} & {r["posting_source_id"] for r in test}
    active = {v.id for v in posting_views() if v.status == "active"}
    id_map = source_id_to_view_id()
    expected = [r for r in split_rows(load_labels(HUMAN_LABELS), "test") if id_map[r["posting_source_id"]] in active]
    assert sorted(r["pair_id"] for r in test) == sorted(r["pair_id"] for r in expected)


def test_rule_rows_are_labelled_by_rules_only(rubric_rows):
    assert rubric_rows
    assert {r["label_source"] for r in rubric_rows} == {"rules"}
    assert {r["rule_set"] for r in rubric_rows} == {"rubric"}
    assert {r["label"] for r in rubric_rows} <= set(CLASSES)
    assert not any("labeller" in r for r in rubric_rows)  # nothing that could pass for a person's label


def test_rule_rows_never_touch_a_test_posting_or_a_human_pair(rubric_rows):
    test_postings = train_human.test_postings()
    assert not {r["posting_source_id"] for r in rubric_rows} & test_postings
    human = {(r["user"], r["posting_source_id"]) for r in load_labels(HUMAN_LABELS)}
    assert not {(r["user"], r["posting_source_id"]) for r in rubric_rows} & human


def test_generator_is_deterministic_and_the_sample_follows_the_seed():
    first = rules_labels.generate("rubric", exclude_postings=train_human.test_postings(), sample=40, seed=3)
    again = rules_labels.generate("rubric", exclude_postings=train_human.test_postings(), sample=40, seed=3)
    other = rules_labels.generate("rubric", exclude_postings=train_human.test_postings(), sample=40, seed=4)
    assert first == again and len(first) == 40
    assert first != other


def test_formula_rule_set_is_the_label_the_feed_shows():
    rows = rules_labels.label_pairs("formula", [("data_01", "fx-001"), ("nursing_01", "fx-001")])
    assert [r["label_source"] for r in rows] == ["rules", "rules"]
    assert {r["label"] for r in rows} <= set(CLASSES)
    with pytest.raises(ValueError):
        rules_labels.label_pairs("llm", [("data_01", "fx-001")])


@pytest.mark.parametrize(("relation", "share", "gates", "label"), [
    ("same", 1.0, {"location": "PASS"}, "strong"),
    ("same", 1.0, {"location": "FAIL"}, "not"),  # any FAIL gate
    ("same", 1.0, {"licence": "UNKNOWN"}, "possible"),  # an open licence question caps strong
    ("same", 0.5, {}, "possible"),
    ("same", 0.2, {}, "not"),  # under a third of the must-haves
    ("related", 1.0, {}, "possible"),  # an adjacent profession is never strong
    ("other", 1.0, {}, "not"),
    ("same", None, {}, "possible"),  # no hard must-have to judge
    ("related", None, {}, "not"),
])
def test_rubric_label_follows_the_readme_rubric(relation, share, gates, label):
    assert rules_labels.rubric_label(relation, share, gates) == label


def test_profession_relation_reads_the_annotation_neighbours():
    assert rules_labels.profession_relation("data", "data") == "same"
    assert rules_labels.profession_relation("data", "software") == "related"
    assert rules_labels.profession_relation("data", "nursing") == "other"


def test_formula_row_reproduces_the_reported_test_baseline_and_a_model_trains():
    test = model_zoo.featurize(train_human.human_rows("test"), catalog=True)
    m = train_human.formula_metrics(test)
    assert round(m["strong_precision"], 3) == 0.875 and round(m["strong_recall"], 3) == 0.636  # matching_report
    proba = train_human.fit_predict("random forest", 0, test.X, np.array(test.label),
                                    np.ones(len(test.label)), test.X[:5])
    assert proba.shape == (5, 3) and abs(proba.sum(axis=1) - 1).max() < 1e-9
