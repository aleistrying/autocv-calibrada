"""Every label CSV reader accepts a sheet saved by Excel or Google Sheets (QA review, Dec 7): a byte-order mark,
CRLF endings, padded cells and capitalised labels read the same as the clean file."""

import pytest

from backend.app.config import REPO_ROOT
from evals import model_zoo, threshold_sweep
from evals.agreement import load_ratings
from ml import train
from ml.labels import read_label_rows

SAMPLE = REPO_ROOT / "data" / "labels" / "labels_sample.csv"


@pytest.fixture
def paths(tmp_path):
    """The first rows of labels_sample.csv, once clean and once as Excel saves an edited copy."""
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()[:13]  # ana and ben, six postings each
    clean = tmp_path / "clean.csv"
    clean.write_text("\n".join(lines) + "\n", encoding="utf-8")
    messy_lines = [lines[0].replace(",", " , ")]
    for line in lines[1:]:
        user, source, profession, label, labeller = line.split(",")
        messy_lines.append(",".join([user, f" {source}", profession, f" {label.capitalize()} ", labeller]))
    messy = tmp_path / "excel.csv"
    messy.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(messy_lines).encode("utf-8") + b"\r\n")
    return clean, messy


def test_read_label_rows_trims_and_lowercases(paths):
    clean, messy = paths
    assert read_label_rows(messy) == read_label_rows(clean)
    assert {r["label"] for r in read_label_rows(messy)} <= {"strong", "possible", "not"}


def test_train_dataset_is_the_same_from_an_excel_file(paths):
    clean, messy = paths
    _, y_clean, kept_clean = train.build_dataset(clean)
    _, y_messy, kept_messy = train.build_dataset(messy)
    assert len(kept_clean) == 12 and list(y_messy) == list(y_clean) and len(kept_messy) == len(kept_clean)


def test_model_zoo_pairs_are_the_same_from_an_excel_file(paths):
    clean, messy = paths
    assert model_zoo.build_pairs(messy).label == model_zoo.build_pairs(clean).label


def test_threshold_sweep_pairs_are_the_same_from_an_excel_file(paths):
    clean, messy = paths
    a = threshold_sweep.fixture_pairs(labels_path=clean)
    b = threshold_sweep.fixture_pairs(labels_path=messy)
    assert a and len(a) == len(b)
    assert [(p.truth, p.bad) for p in a] == [(p.truth, p.bad) for p in b]


def test_agreement_reads_ratings_saved_with_a_bom(tmp_path):
    path = tmp_path / "ratings.csv"
    path.write_bytes(b"\xef\xbb\xbfposting_id , my_rating\r\n12,4\r\n13,2\r\n")
    ratings, columns = load_ratings(path)
    assert columns == ["my_rating"] and ratings == {"12": {"my_rating": 4.0}, "13": {"my_rating": 2.0}}
