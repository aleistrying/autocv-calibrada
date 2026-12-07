"""data/labels/generate_pairs.py writes LF line endings, like the committed pairs_unlabelled.csv (QA review, Dec 7:
csv's default CRLF made every rerun show the file as changed)."""

import importlib.util

from backend.app.config import REPO_ROOT


def _module():
    spec = importlib.util.spec_from_file_location("generate_pairs", REPO_ROOT / "data" / "labels" / "generate_pairs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_write_csv_uses_lf(tmp_path):
    path = tmp_path / "pairs.csv"
    _module().write_csv(path, [{"user": "ana", "posting_source_id": "fx-001"}])
    data = path.read_bytes()
    assert b"\r\n" not in data
    assert data == b"user,posting_source_id\nana,fx-001\n"


def test_committed_pairs_file_has_lf_endings():
    assert b"\r\n" not in (REPO_ROOT / "data" / "labels" / "pairs_unlabelled.csv").read_bytes()
