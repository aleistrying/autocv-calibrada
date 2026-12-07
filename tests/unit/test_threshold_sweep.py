"""Threshold sweep (evals/threshold_sweep.py): relabelling per grid point, the metrics, both truth sources."""

import csv

from backend.app import models  # noqa: F401 - registers the tables the DB fixtures create
from evals import threshold_sweep as ts
from evals.suites import matching
from ml.score import DEFAULT_THRESHOLDS, SKILL_FLOOR, fit_label


def pair(fit, cov, truth, elig="PASS", years_unknown=False, bad=None):
    return ts.Pair(fit=fit, cov=cov, elig=elig, years_unknown=years_unknown, truth=truth,
                   bad=(truth == "not") if bad is None else bad)


def test_fit_label_skill_floor_override_defaults_to_skill_floor():
    th = DEFAULT_THRESHOLDS
    assert fit_label(0.8, 0.75, th) == fit_label(0.8, 0.75, th, skill_floor=SKILL_FLOOR) == "strong"
    assert fit_label(0.8, 0.75, th, skill_floor={"strong": 0.8, "possible": 0.25}) == "possible"


def test_shown_label_follows_threshold_floor_fail_and_years_cap():
    assert ts.shown_label(pair(0.75, 0.6, "strong"), 0.70, 0.50) == "strong"
    assert ts.shown_label(pair(0.75, 0.6, "strong"), 0.80, 0.50) == "possible"  # under the strong threshold
    assert ts.shown_label(pair(0.75, 0.6, "strong"), 0.70, 0.65) == "possible"  # under the skill floor
    assert ts.shown_label(pair(0.75, None, "strong"), 0.70, 0.75) == "possible"  # no skills listed: not strong
    assert ts.shown_label(pair(0.9, 1.0, "not", elig="FAIL"), 0.70, 0.50) == "not"  # a FAIL gate hides it
    assert ts.shown_label(pair(0.9, 1.0, "strong", years_unknown=True), 0.70, 0.50) == "possible"
    assert ts.shown_label(pair(0.3, 1.0, "not"), 0.70, 0.50) == "not"  # weak is shown as not


def test_sweep_counts_false_strong_and_grid_size():
    pairs = [pair(0.9, 1.0, "strong"), pair(0.75, 0.6, "not"), pair(0.5, 0.5, "possible")]
    rows = ts.sweep(pairs, [0.70, 0.80], [0.50, 0.70])
    assert len(rows) == 4
    loose = next(r for r in rows if (r["strong"], r["floor"]) == (0.70, 0.50))
    strict = next(r for r in rows if (r["strong"], r["floor"]) == (0.80, 0.50))
    assert loose["called_strong"] == 2 and loose["false_strong"] == 1 and loose["strong_precision"] == 0.5
    assert strict["called_strong"] == 1 and strict["false_strong"] == 0 and strict["strong_precision"] == 1.0


def test_rating_class():
    assert [ts.rating_class(r) for r in (5, 4, 3.5, 3, 2.5, 1)] == ["strong", "strong", "possible", "possible",
                                                                      "not", "not"]


def test_default_point_on_fixtures_reproduces_the_matching_suite():
    """At the current defaults the sweep's 3-class label is exactly the matching suite's feed_classes run."""
    pairs = ts.fixture_pairs()
    row = ts.evaluate(pairs, DEFAULT_THRESHOLDS["strong"], SKILL_FLOOR["strong"])
    feed = next(r for r in matching.run("t") if r.variant == "feed_classes").metrics
    assert len(pairs) == 64
    assert round(row["macro_f1"], 4) == feed["macro_f1"] and round(row["accuracy"], 4) == feed["accuracy"]


def test_ratings_mode_on_a_seeded_db(seeded, session, tmp_path):
    """Ratings mode joins the CSV's posting_id to source_id and turns 1-5 ratings into classes."""
    from sqlalchemy import select

    from backend.app.models import Posting

    sids = [s for (s,) in session.execute(select(Posting.source_id).order_by(Posting.id).limit(4))]
    path = tmp_path / "ratings.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posting_id", "combined_fit"])
        for sid, rating in zip(sids, [5, 3, 1, ""], strict=True):
            w.writerow([sid, rating])
    pairs = ts.ratings_pairs("ana.demo@example.com", str(path), "combined_fit")
    assert sorted(p.truth for p in pairs) == ["not", "possible", "strong"]  # the blank rating is skipped
    assert sum(p.bad for p in pairs) == 1
