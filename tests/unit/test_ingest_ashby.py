"""Ashby adapter, the wider Canadian board list and the catalog measurement, on saved payloads (no network)."""

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from ingest import canada
from ingest.normalize import normalize
from ingest.pipeline import _prefix, board_adapters, load_sources
from ingest.sources import archive
from ingest.sources.ashby import AshbySource, ashby_location
from ingest.sources.greenhouse import GreenhouseSource

FIX = Path(__file__).resolve().parents[1] / "fixtures"
DAY = date(2026, 12, 6)
ASHBY = json.loads((FIX / "ashby_sample.json").read_text())
GREENHOUSE = json.loads((FIX / "greenhouse_sample.json").read_text())


def fixed(data):
    return lambda url, params=None: data


def test_ashby_keeps_canadian_listed_jobs_only():
    src = AshbySource("examplefin", "Example Fin", get_json=fixed(ASHBY))
    jobs = {j.title: j for j in src.fetch()}
    # London-only is skipped even though its description mentions Canada; the unlisted job is never shown.
    assert sorted(jobs) == ["Customer Support Representative", "Machine Learning Engineer", "Payroll Specialist"]
    assert src.skipped_non_canada == 1
    payroll = jobs["Payroll Specialist"]
    assert payroll.source == "ashby" and payroll.source_id == "examplefin:11111111-aaaa-4bbb-8ccc-000000000001"
    assert payroll.company == "Example Fin" and payroll.url.startswith("https://jobs.ashbyhq.com/examplefin/")
    assert payroll.published_at.year == 2026


def test_ashby_location_joins_primary_and_secondary_places():
    job = ASHBY["jobs"][1]
    assert ashby_location(job) == ("San Francisco, California, United States; "
                                   "Montreal, Quebec, Canada")
    assert ashby_location({"location": "Remote"}) == "Remote"
    assert ashby_location({}) is None


def test_ashby_postings_normalize_like_any_other_board():
    rows = {n.title: n for n in map(normalize, AshbySource("examplefin", get_json=fixed(ASHBY)).fetch())}
    payroll = rows["Payroll Specialist"]
    assert (payroll.city, payroll.province, payroll.country) == ("Toronto", "ON", "CA")
    assert payroll.work_mode == "hybrid"  # from Ashby's workplaceType
    assert (payroll.salary_min, payroll.salary_max, payroll.salary_currency) == (62000, 74000, "CAD")
    ml = rows["Machine Learning Engineer"]
    assert (ml.city, ml.province, ml.work_mode) == ("Montreal", "QC", "onsite")
    support = rows["Customer Support Representative"]
    assert support.work_mode == "remote" and support.country == "CA"


def test_ashby_payload_is_archived_and_replays_the_same(tmp_path):
    live = AshbySource("examplefin", get_json=fixed(ASHBY), on_payload=archive.saver("ashby:examplefin", DAY, tmp_path))
    first = [j.source_id for j in live.fetch()]
    path = archive.payload_path("ashby:examplefin", DAY, tmp_path)
    assert path.name == "ashby_examplefin.json.gz"
    assert [j.source_id for j in AshbySource("examplefin", get_json=archive.replay_get_json(path)).fetch()] == first
    assert _prefix(live) == ("ashby", "examplefin:")


def test_board_adapters_read_both_config_shapes():
    io = lambda name: {}  # noqa: E731
    enabled = {"greenhouse": {"enabled": True, "boards": [{"token": "a"}]},
               "lever": {"enabled": False, "companies": [{"company": "b"}]},
               "ashby": {"enabled": True, "boards": [{"org": "c", "company": "C"}]}}
    assert [a.name for a in board_adapters(enabled, io)] == ["greenhouse:a", "ashby:c"]
    plain = {"greenhouse": [{"token": "a"}], "lever": [{"company": "b"}], "ashby": [{"org": "c"}]}
    assert [a.name for a in board_adapters(plain, io)] == ["greenhouse:a", "lever:b", "ashby:c"]


def test_canada_board_list_is_valid_and_off_in_the_daily_catalog():
    cfg = yaml.safe_load(canada.CANADA_YAML.read_text())
    adapters = board_adapters(cfg, lambda name: {})
    names = [a.name for a in adapters]
    assert len(names) == len(set(names)) and len(names) >= 40
    assert any(n.startswith("ashby:") for n in names)
    sources = yaml.safe_load(canada.SOURCES_YAML.read_text())
    assert sources["canada_boards"]["enabled"] is False  # turning it on is a cost decision (LLM extraction)


def test_canada_boards_join_the_live_catalog_only_when_enabled(tmp_path):
    extra = tmp_path / "extra.yaml"
    extra.write_text(yaml.safe_dump({"greenhouse": [{"token": "faire"}, {"token": "newco"}],
                                     "ashby": [{"org": "examplefin"}]}))
    cfg = yaml.safe_load(canada.SOURCES_YAML.read_text())
    cfg["canada_boards"] = {"enabled": True, "path": str(extra)}
    src = tmp_path / "sources.yaml"
    src.write_text(yaml.safe_dump(cfg))
    names = [s.name for s in load_sources(src, live=True, raw_dir=tmp_path)]
    assert names.count("greenhouse:faire") == 1  # already in sources.yaml: not added twice
    assert "greenhouse:newco" in names and "ashby:examplefin" in names
    assert "ashby:examplefin" not in [s.name for s in load_sources(src, live=False)]


def test_measure_counts_current_added_and_combined():
    lists = {"current": [GreenhouseSource("examplecorp", get_json=fixed(GREENHOUSE))],
             "added": [AshbySource("examplefin", get_json=fixed(ASHBY)),
                       AshbySource("deadboard", get_json=lambda url, params=None: (_ for _ in ()).throw(
                           FileNotFoundError("no payload")))]}
    report = canada.measure(lists)
    assert report["added"]["canadian"] == 3 and report["added"]["postings_on_boards"] == 4
    assert report["added"]["boards_ok"] == 1 and report["added"]["boards_failed"] == 1
    assert report["boards"]["ashby:deadboard"] == {"list": "added", "ok": False, "error": "FileNotFoundError"}
    assert report["combined"]["canadian"] == report["current"]["canadian"] + 3
    assert report["added"]["by_province"] == {"ON": 1, "QC": 1, "unknown": 1}
    assert report["added"]["by_group"] == {"accounting": 1,  # "Payroll Specialist", diverse.py title rules
                                           "other: software and data": 1, "other: customer support": 1}
    assert report["added"]["by_work_mode"] == {"hybrid": 1, "onsite": 1, "remote": 1}


@pytest.mark.parametrize("title,group", [
    ("Registered Nurse", "nurse"),                    # the 8 groups of diverse.py come first
    ("Room Attendant - Fairmont Banff Springs", "other: hospitality and food"),
    ("Sales Associate, Yorkdale", "other: retail and store"),
    ("Senior Backend Engineer", "other: software and data"),
    ("Account Executive, Mid-Market", "other: sales and marketing"),
    ("Level Designer", "other: design and games"),
    ("Underwriter, Commercial Lines", "other: finance, banking and insurance"),
    ("Talent Acquisition Partner", "other: people, legal and admin"),
    ("Vehicle Inspector (Evening Shift)", "other: production, inspection and vehicles"),
    ("Gardener", "other"),
])
def test_role_group_for_the_report(title, group):
    assert canada.role_group(title) == group


def test_measure_dedupes_the_same_posting_on_two_boards():
    report = canada.measure({"current": [AshbySource("examplefin", get_json=fixed(ASHBY))],
                             "added": [AshbySource("examplefin", get_json=fixed(ASHBY))]})
    assert report["combined"]["canadian"] == 6 and report["combined"]["unique"] == 3


def test_ashby_board_runs_through_the_pipeline_and_lifecycle(session):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from backend.app.models import Posting
    from ingest.pipeline import run_source

    day1 = datetime(2026, 12, 1, 12, tzinfo=UTC)
    assert run_source(session, AshbySource("examplefin", get_json=fixed(ASHBY)), day1).counts["new"] == 3
    fewer = {"jobs": [j for j in ASHBY["jobs"] if j["title"] != "Payroll Specialist"]}
    for days in (1, 2):
        run_source(session, AshbySource("examplefin", get_json=fixed(fewer)), day1 + timedelta(days=days))
    status = {p.title: p.status for p in session.scalars(select(Posting).where(Posting.source == "ashby"))}
    assert status == {"Payroll Specialist": "gone", "Machine Learning Engineer": "active",
                      "Customer Support Representative": "active"}
