"""backend/app/shared.py: the standard-library helpers every package imports instead of copying."""

from datetime import UTC, datetime, timedelta, timezone

from backend.app import shared
from backend.app.services import demo_data, jobs
from ml import fixture_views, gates


def test_read_jsonl_skips_blank_lines(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"a": 1}\n\n  \n{"a": 2}\n', encoding="utf-8")
    assert shared.read_jsonl(path) == [{"a": 1}, {"a": 2}]
    assert shared.read_jsonl(str(path)) == [{"a": 1}, {"a": 2}]


def test_fixture_readers_still_return_the_same_rows():
    """The two fixture wrappers now delegate to read_jsonl: same rows as reading the file directly."""
    direct = shared.read_jsonl(fixture_views.FIXTURES / "users.jsonl")
    assert fixture_views._jsonl("users.jsonl") == direct == demo_data._jsonl("users.jsonl")
    assert len(direct) >= 2


def test_as_utc_reads_naive_as_utc_and_keeps_aware():
    naive = datetime(2026, 12, 1, 9, 30)
    assert shared.as_utc(naive) == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
    toronto = datetime(2026, 12, 1, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert shared.as_utc(toronto) is toronto


def test_callers_use_the_one_helper():
    assert gates.as_utc is shared.as_utc and jobs.as_utc is shared.as_utc


def test_file_hash_matches_the_two_hashes_it_replaced(tmp_path):
    """evals.history.dataset_hash (16 chars over several files) and ml/train's model version (12 chars over one)."""
    import hashlib

    from evals.history import dataset_hash

    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_bytes(b'{"a": 1}\n')
    b.write_bytes(b'{"b": 2}\n')
    both = hashlib.sha256(a.read_bytes() + b.read_bytes()).hexdigest()
    assert shared.file_hash(a, b) == dataset_hash(a, b) == both[:16]
    assert shared.file_hash(a, length=12) == hashlib.sha256(a.read_bytes()).hexdigest()[:12]


def test_fixture_source_reads_every_posting_through_read_jsonl():
    from ingest.sources.fixture import FIXTURE_FILE, FixtureSource

    postings = list(FixtureSource(rebase_dates=False).fetch())
    assert [p.source_id for p in postings] == [r["source_id"] for r in shared.read_jsonl(FIXTURE_FILE)]


def test_per_year_is_the_one_hourly_to_yearly_rule():
    from ml.scorers import HOURS_PER_YEAR, per_year

    assert per_year(30, "hour") == 30 * HOURS_PER_YEAR == 60000
    assert per_year(80000, "year") == per_year(80000, None) == per_year(80000, "unknown") == 80000
