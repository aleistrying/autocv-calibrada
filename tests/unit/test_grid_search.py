"""Grid search (evals/grid_search.py): the vectorized label matches ml.score, and the silver CSV reader."""

import numpy as np

from evals import grid_search as gs


def test_vectorized_labels_reproduce_the_sweep_at_main_and_branch():
    """Relabelling the rubric pairs at main's and the branch's settings gives the sweep's macro-F1 (0.703, 0.838)."""
    a, _ = gs.build(None)
    idx = {"rubric": np.where(a["set_id"] == 0)[0], "silver": np.where(a["set_id"] == 1)[0],
           "cross": np.where(a["set_id"] == 2)[0], "same": np.where(a["set_id"] == 3)[0]}
    got = {}
    for name, p in (("main", gs.MAIN), ("branch", gs.BRANCH)):
        pred = gs.labels(a, gs.fit_for(a, p["weights"]), p, gs.mins_of(p))
        got[name] = gs.counts(a, pred, idx).metrics(range(gs.K_FOLDS))
    assert round(got["main"]["rubric_macro_f1"], 3) == 0.703
    assert round(got["branch"]["rubric_macro_f1"], 3) == 0.838
    assert got["branch"]["cross_strong"] <= got["main"]["cross_strong"]


def test_silver_reader_keeps_every_labelled_row_and_counts_the_tags(tmp_path):
    """A synthetic Pair Labeler CSV: tagged and untagged rows are both silver; a blank label is skipped."""
    path = tmp_path / "pairs.csv"
    path.write_text("pair_id,user,posting_source_id,job_title,label,justification\n"
                    "p1,data_01,fx-001,Analyst,strong,[AI clear-case] 3/3 must skills\n"
                    "p2,data_01,fx-002,Nurse,not,[AI draft, reviewed?] other field\n"
                    "p3,legal_01,fx-003,Clerk,possible,1/3 must skills\n"
                    "p4,legal_01,fx-004,Clerk,,\n", encoding="utf-8")
    labels, stats = gs.silver_labels(str(path))
    assert labels == {("data_01", "fx-001"): "strong", ("data_01", "fx-002"): "not", ("legal_01", "fx-003"): "possible"}
    assert stats == {"rows": 4, "ai_tagged": 2, "untagged": 1, "no_label": 1}


def test_weights_sum_to_100_and_include_the_current_ones():
    options = gs.weight_options()
    assert options[0] == gs.MAIN["weights"] and all(sum(w) == 100 for w in options)
