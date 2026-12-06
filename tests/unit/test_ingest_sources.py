"""Canada filter, salary and work-mode edge cases, the raw payload archive and which sources load (no network)."""

import json
from datetime import date
from pathlib import Path

import pytest

from ingest.normalize import is_canadian, parse_location, parse_salary, parse_work_mode
from ingest.pipeline import load_sources
from ingest.sources import archive
from ingest.sources.greenhouse import GreenhouseSource

FIX = Path(__file__).resolve().parents[1] / "fixtures"
DAY = date(2026, 12, 6)


@pytest.mark.parametrize("location,description,expected", [
    ("Toronto, ON", "", True),
    ("London, ON", "", True),                       # London, Ontario
    ("London", "We hire in Canada too.", False),     # London alone = London, UK (seen on Stripe, Figma)
    ("Dublin/London", "", False),
    ("Remote Poland", "Offices in Canada and the US.", False),  # names another country (seen on Affirm)
    ("Remote US", "", False),
    ("Amsterdam, NL", "", False),                   # NL here is the Netherlands, not Newfoundland
    ("Remote", "Open to candidates anywhere in Canada.", True),
    ("Remote", "US only.", False),
    ("US / Canada", "", True),
    ("Remote - Ontario, Canada", "", True),
    ("Bellevue, WA, United States; San Francisco, CA, United States; Toronto, ON, Canada", "", True),
    ("Richmond, VA", "", False),
])
def test_canada_filter_edge_cases(location, description, expected):
    assert is_canadian(location, description) is expected


def test_ambiguous_city_needs_a_canadian_marker():
    assert parse_location("London")[0] is None
    assert parse_location("London, Ontario, Canada") == ("London", "ON", "CA")
    assert parse_location("Victoria, BC")[1] == "BC"


def test_archive_saves_payload_and_replay_gives_the_same_postings(tmp_path):
    data = json.loads((FIX / "greenhouse_sample.json").read_text())
    live = GreenhouseSource("examplecorp", get_json=lambda url, params=None: data,
                            on_payload=archive.saver("greenhouse:examplecorp", DAY, tmp_path))
    first = [j.source_id for j in live.fetch()]
    path = archive.payload_path("greenhouse:examplecorp", DAY, tmp_path)
    assert path == tmp_path / "2026-12-06" / "greenhouse_examplecorp.json.gz" and path.exists()
    replay = GreenhouseSource("examplecorp", get_json=archive.replay_get_json(path))
    assert [j.source_id for j in replay.fetch()] == first


def test_health_check_does_not_overwrite_the_archive(tmp_path):
    calls = []
    src = GreenhouseSource("x", get_json=lambda url, params=None: {"jobs": []}, on_payload=calls.append)
    src.health()
    assert calls == []  # only a full fetch is archived


def test_live_boards_load_only_when_asked(tmp_path):
    assert [s.name for s in load_sources(live=False)] == ["fixture"]
    live = load_sources(live=True, raw_dir=tmp_path)
    names = [s.name for s in live]
    assert "greenhouse:faire" in names and "lever:spotify" in names
    assert 10 <= len(names) - 1 <= 15  # 10-15 verified boards plus the fixture source
    assert all(s.on_payload for s in live if s.name != "fixture")


def test_replay_reads_the_saved_day_and_a_missing_file_fails_the_fetch(tmp_path):
    adapters = {s.name: s for s in load_sources(replay_day=DAY, raw_dir=tmp_path)}
    with pytest.raises(FileNotFoundError):
        list(adapters["greenhouse:faire"].fetch())


# Salary and work-mode shapes seen on the live boards on 2026-12-06 (text rewritten, numbers kept generic).
@pytest.mark.parametrize("text,expected", [
    # "N-M" with no currency mark is never a salary
    ("5-7 years of experience. Pay: $120,000 - $140,000 per year", (120000, 140000, "CAD", "year")),
    ("Closing 8-10 deals a year with an average deal size of $200K+.", (None, None, None, "unknown")),
    ("Owned product lines generating $100M+ in revenue.", (None, None, None, "unknown")),
    ("Raised $5 million last year.", (None, None, None, "unknown")),
    # em dash, CAD on both sides, cents
    ("Canada Pay Range\n$100,000—$130,000 CAD", (100000, 130000, "CAD", "year")),
    ("The range in the Toronto area is CAD $90,000 - CAD $110,000, not inclusive of equity.",
     (90000, 110000, "CAD", "year")),
    ("The expected salary range for this role is $95,000.00 - $118,000.00 CAD.", (95000, 118000, "CAD", "year")),
    ("CAN base pay range per year: 150,000 - 210,000 CAD", (150000, 210000, "CAD", "year")),
    # US range listed first, Canadian range later: Canada wins
    ("The range in the San Francisco Bay area is:\n$250,000—$330,000 USD\n"
     "The range for candidates located in Canada is:\n$115,000—$157,000 CAD", (115000, 157000, "CAD", "year")),
    # monthly pay becomes yearly
    ("The minimum and maximum salary for this position is CA$6000 - CA$7500 monthly.", (72000, 90000, "CAD", "year")),
    # French: amount then $, "à", per hour
    ("L'échelle salariale de base prévue est de 34 $ à 36 $/heure CAD.", (34, 36, "CAD", "hour")),
    ("La fourchette de salaire de base est de CAD $61,200 - CAD $76,500.", (61200, 76500, "CAD", "year")),
])
def test_salary_parser_on_live_board_shapes(text, expected):
    assert parse_salary(text) == expected


@pytest.mark.parametrize("description,expected", [
    ("Long intro... This role will be in-office on a hybrid schedule, 3 days a week.", "hybrid"),
    ("Ce poste sera en présentiel selon un calendrier hybride.", "hybrid"),
    ("We are remote-first.", "remote"),
    ("...benefits...\n#LI-Remote", "remote"),
    ("You will work with remote teams across time zones.", "unknown"),  # a bare "remote" deep in the text
])
def test_work_mode_from_explicit_phrases_anywhere(description, expected):
    assert parse_work_mode("Toronto, ON", "Engineer", "", full_description=description) == expected
