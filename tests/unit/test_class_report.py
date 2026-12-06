"""class_report: accuracy next to macro-F1, per-class precision / recall and the majority baseline."""

import pytest

from evals.metrics import class_report, macro_f1
from evals.suites.agent import class_metrics
from evals.suites.matching import decision_report, shown_class


def test_all_majority_predictions_look_good_on_accuracy_but_not_on_macro_f1():
    gold = ["not"] * 8 + ["strong", "possible"]
    rep = class_report(gold, ["not"] * 10, labels=["strong", "possible", "not"])
    assert rep["accuracy"] == pytest.approx(0.8)
    assert rep["majority_accuracy"] == pytest.approx(0.8)
    # F1(not) = 2*0.8*1/(1.8) = 0.889; strong and possible score 0 -> mean 0.296
    assert rep["macro_f1"] == pytest.approx((16 / 18) / 3)
    assert rep["majority_macro_f1"] == pytest.approx(rep["macro_f1"])
    assert rep["precision_strong"] == 0.0 and rep["recall_not"] == 1.0
    assert (rep["n_not"], rep["n_strong"], rep["n_possible"]) == (8.0, 1.0, 1.0)


def test_prefix_and_per_class_numbers():
    rep = class_report(["a", "a", "b", "b"], ["a", "b", "b", "b"], prefix="x_")
    assert rep["x_accuracy"] == pytest.approx(0.75)
    assert rep["x_precision_b"] == pytest.approx(2 / 3) and rep["x_recall_b"] == 1.0
    assert rep["x_precision_a"] == 1.0 and rep["x_recall_a"] == 0.5
    assert rep["x_majority_accuracy"] == pytest.approx(0.5)


def test_empty_and_mismatched_inputs():
    assert class_report([], []) == {}
    with pytest.raises(ValueError):
        class_report(["a"], [])


def test_macro_f1_skips_a_class_nobody_used():
    assert macro_f1(["a", "a"], ["a", "a"], ["a", "b"]) == 1.0


def test_feed_label_and_yes_no_decision():
    assert shown_class("FAIL", "strong") == "not"
    assert shown_class("PASS", "weak") == "not"
    assert shown_class("UNKNOWN", "possible") == "possible"
    rep = decision_report("shown_", [1, 0, 0, 0], [1, 1, 0, 0])
    assert rep["shown_n_yes"] == 1.0 and rep["shown_accuracy"] == pytest.approx(0.75)
    assert rep["shown_majority_accuracy"] == pytest.approx(0.75)
    assert set(rep) == {f"shown_{k}" for k in ("n_yes", "n_no", "accuracy", "macro_f1", "majority_accuracy",
                                               "majority_macro_f1")}


def test_agent_class_metrics_keep_tool_accuracy_single():
    rows = [{"expected_tool": "search_jobs", "tool": "search_jobs", "no_match_expected": False, "no_match": False},
            {"expected_tool": "skill_gaps", "tool": None, "no_match_expected": True, "no_match": True}]
    m = class_metrics(rows)
    assert "tool_accuracy" not in m  # the agent suite already reports it
    assert m["tool_recall_skill_gaps"] == 0.0 and m["tool_n_none"] == 0.0
    assert m["nm_recall_no_match"] == 1.0 and m["nm_macro_f1"] == 1.0
