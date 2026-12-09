"""evals/agreement.py: Spearman with ties, the join on source_id, the label x rating table and false strong."""

import json

import pytest

from backend.app.config import REPO_ROOT
from evals.agreement import agreement, average_ranks, load_matches, load_ratings, main, spearman, to_markdown

RATINGS = REPO_ROOT / "evals" / "fixtures" / "ratings_ana_synthetic.csv"  # synthetic, for the demo user Ana

# Hand-set AutoCV output for the synthetic ratings: {source_id: (fit, shown label)}.
MATCHES = {
    "fx-005": (0.90, "strong"), "fx-008": (0.80, "strong"), "fx-023": (0.85, "strong"),
    "fx-027": (0.75, "strong"), "fx-034": (0.72, "strong"), "fx-006": (0.60, "blocked"),
    "fx-033": (0.50, "possible"), "fx-001": (0.40, "weak"), "fx-009": (0.30, "weak"),
    "fx-013": (0.20, "blocked"), "fx-021": (0.25, "blocked"),
    "fx-500": (0.99, "strong"),  # in the DB but not rated: ignored
}


# ------------------------------------------------------------------ statistics
def test_average_ranks_with_ties():
    assert average_ranks([10, 20, 20, 30]) == [1, 2.5, 2.5, 4]
    assert average_ranks([3, 1, 3, 3]) == [3, 1, 3, 3]  # ranks 2, 3, 4 averaged
    assert average_ranks([]) == []


def test_spearman_perfect_inverse_and_undefined():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [9, 7, 5, 1]) == pytest.approx(-1.0)
    assert spearman([1, 2, 3], [5, 5, 5]) is None  # a constant side has no ranking
    assert spearman([1], [2]) is None


def test_spearman_with_ties_hand_checked():
    # y ranks: 5->1, 6->2, 7->3.5, 8->5, 7->3.5. dx = -2,-1,0,1,2; dy = -2,-1,.5,2,.5
    # sxy = 4+1+0+2+1 = 8, sxx = 10, syy = 9.5 -> 8 / sqrt(95)
    assert spearman([1, 2, 3, 4, 5], [5, 6, 7, 8, 7]) == pytest.approx(8 / 95 ** 0.5)
    # Monotone but nonlinear is still 1: Spearman only sees the order.
    assert spearman([1, 2, 3, 4], [1, 4, 9, 100]) == pytest.approx(1.0)


# ------------------------------------------------------------------ inputs
def test_load_ratings_reads_columns_and_blanks():
    ratings, columns = load_ratings(RATINGS)
    assert columns == ["skill_fit", "combined_fit"]
    assert len(ratings) == 13
    assert ratings["fx-021"] == {"skill_fit": 1, "combined_fit": None}


def test_load_ratings_rejects_out_of_range(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("posting_id,skill_fit\nfx-001,7\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_ratings(bad)


# ------------------------------------------------------------------ the report on synthetic data
def test_join_skips_unknown_ids_and_counts_them():
    ratings, columns = load_ratings(RATINGS)
    report = agreement(MATCHES, ratings, columns)
    assert report["joined"] == 11 and report["unknown_ids"] == 2  # fx-998 and fx-999 are not in the DB
    assert report["columns"]["skill_fit"]["n"] == 11
    assert report["columns"]["combined_fit"]["n"] == 10  # fx-021 has no combined_fit


def test_label_by_rating_table_and_false_strong():
    ratings, columns = load_ratings(RATINGS)
    cols = agreement(MATCHES, ratings, columns)["columns"]
    skill, combined = cols["skill_fit"], cols["combined_fit"]
    assert skill["table"]["strong"] == {"1": 0, "2": 1, "3": 1, "4": 2, "5": 1}
    assert skill["table"]["blocked"] == {"1": 2, "2": 0, "3": 0, "4": 1, "5": 0}
    assert skill["table"]["possible"] == {"1": 0, "2": 1, "3": 0, "4": 0, "5": 0}
    assert skill["table"]["weak"] == {"1": 0, "2": 1, "3": 1, "4": 0, "5": 0}
    assert (skill["strong"], skill["false_strong"]) == (5, 1)  # fx-027
    assert (combined["strong"], combined["false_strong"]) == (5, 2)  # fx-027 and fx-034
    # Reference values cross-checked once with scipy.stats.spearmanr (not a dependency).
    assert skill["spearman"] == pytest.approx(0.8374, abs=1e-4)
    assert combined["spearman"] == pytest.approx(0.8103, abs=1e-4)


# ------------------------------------------------------------------ against the seeded demo DB
def test_report_on_the_seeded_demo_user(seeded):
    matches = load_matches(seeded, "ana.demo@example.com")
    ratings, columns = load_ratings(RATINGS)
    report = agreement(matches, ratings, columns)
    assert report["joined"] == 11 and report["unknown_ids"] == 2
    for col in columns:
        c = report["columns"][col]
        assert sum(sum(row.values()) for row in c["table"].values()) == c["n"]
        assert c["spearman"] is not None


def test_cli_prints_numbers_only_and_writes_json(seeded, tmp_path, capsys):
    seeded.commit()
    out = tmp_path / "agreement.json"
    main(["--ratings", str(RATINGS), "--email", "ana.demo@example.com", "--json", str(out)])
    printed = capsys.readouterr().out
    assert "| skill_fit | 11 |" in printed and "| combined_fit | 10 |" in printed
    assert "Data Analyst" not in printed and "Maplewave" not in printed  # no posting text
    assert json.loads(out.read_text(encoding="utf-8"))["joined"] == 11


def test_unknown_email_is_an_error(seeded):
    with pytest.raises(ValueError):
        load_matches(seeded, "nobody@example.com")


def test_real_sheet_shapes_half_points_text_and_note_columns(tmp_path):
    """Tracking sheets mix ratings with notes: half points count, text cells are skipped, text columns are ignored."""
    from evals.agreement import agreement, load_ratings

    csv_path = tmp_path / "sheet.csv"
    csv_path.write_text("posting_id,skill_fit,notes,combined_fit\n"
                        "a,4.5,great team,2\n"
                        "b,n/a,remote only,1.5\n"
                        "c,2,,3\n", encoding="utf-8")
    ratings, columns = load_ratings(csv_path)
    assert columns == ["skill_fit", "combined_fit"]  # "notes" has no numbers, so it is not a rating column
    assert ratings["a"] == {"skill_fit": 4.5, "combined_fit": 2.0} and ratings["b"]["skill_fit"] is None
    report = agreement({"a": (0.9, "strong"), "b": (0.8, "strong"), "c": (0.2, "weak")}, ratings, columns)
    combined = report["columns"]["combined_fit"]
    assert combined["n"] == 3 and combined["false_strong"] == 2  # 2 and 1.5 are both <= 2
    assert report["columns"]["skill_fit"]["table"]["strong"]["5"] == 1  # 4.5 is shown in the 5 column


def test_only_named_columns_and_out_of_scale_still_fails(tmp_path):
    import pytest

    from evals.agreement import load_ratings

    csv_path = tmp_path / "sheet.csv"
    csv_path.write_text("posting_id,skill_fit,salary_k\na,4,120\n", encoding="utf-8")
    assert load_ratings(csv_path, ["skill_fit"])[1] == ["skill_fit"]
    with pytest.raises(ValueError, match="outside 1..5"):
        load_ratings(csv_path)  # salary_k is numeric but not a rating: the scale check catches it
    with pytest.raises(ValueError, match="no column"):
        load_ratings(csv_path, ["combined_fit"])


# ------------------------------------------------------------------ cells that used to be lost silently
def test_a_rating_with_a_trailing_note_keeps_its_number(tmp_path):
    """Real sheet: combined_fit cells such as "5 interest-only" and "1.5 interest-only" were read as text and
    dropped, so those postings vanished from the table. The leading number is the rating; a pure note is not."""
    sheet = tmp_path / "r.csv"
    sheet.write_text("posting_id,skill_fit,combined_fit\n"
                     "a,no requirements,5 interest-only\n"
                     "b,3,1.5 interest-only\n"
                     "c,4,\"4,5\"\n"
                     "d,2,n/a\n", encoding="utf-8")
    ratings, columns = load_ratings(sheet)
    assert columns == ["skill_fit", "combined_fit"]
    assert ratings["a"] == {"skill_fit": None, "combined_fit": 5}
    assert ratings["b"] == {"skill_fit": 3, "combined_fit": 1.5}
    assert ratings["c"] == {"skill_fit": 4, "combined_fit": 4.5}
    assert ratings["d"] == {"skill_fit": 2, "combined_fit": None}


def test_duplicate_posting_rows_merge_instead_of_overwriting(tmp_path):
    sheet = tmp_path / "r.csv"
    sheet.write_text("posting_id,skill_fit,combined_fit\n a ,3,\na,,4\n", encoding="utf-8")
    ratings, _ = load_ratings(sheet)
    assert ratings == {"a": {"skill_fit": 3, "combined_fit": 4}}  # the blank second cell does not erase the 3


def test_report_counts_joined_postings_left_without_a_rating():
    ratings = {"p1": {"skill_fit": 4}, "p2": {"skill_fit": None}, "p3": {"skill_fit": 2}}
    matches = {"p1": (0.8, "strong"), "p2": (0.5, "possible"), "p3": (0.2, "weak")}
    report = agreement(matches, ratings, ["skill_fit"])
    col = report["columns"]["skill_fit"]
    assert (col["n"], col["unrated"]) == (2, 1)  # nothing is lost without being counted
    assert "unrated" in to_markdown(report)
