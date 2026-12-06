"""Normalization, source adapters on recorded JSON (no network), Slack formatting."""

import json
from pathlib import Path

import pytest

from ingest.alerts.slack import format_digest, send
from ingest.normalize import html_to_text, normalize, parse_location, parse_salary
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource

FIX = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.mark.parametrize("text,expected", [
    ("$65,000 - $78,000 per year", (65000, 78000, "CAD", "year")),
    ("Pay: $32.50/hour", (32.5, 32.5, "CAD", "hour")),
    ("$90K–$110K", (90000, 110000, "CAD", "year")),
    ("CAD 70,000 to 85,000 annually", (70000, 85000, "CAD", "year")),
    ("$28 to $34 an hour", (28, 34, "CAD", "hour")),
    ("USD 120,000 - 140,000", (120000, 140000, "USD", "year")),  # no FX conversion
    ("Competitive salary", (None, None, None, "unknown")),
])
def test_salary_parser(text, expected):
    assert parse_salary(text) == expected


def test_html_and_location_normalization():
    assert html_to_text("&lt;p&gt;Hi&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;") == "Hi\n- SQL"
    assert parse_location("Montréal, Quebec, Canada") == ("Montreal", "QC", "CA")
    assert parse_location("San Francisco, CA")[2] is None  # CA = California, not Canada


def test_greenhouse_adapter_filters_to_canada_with_recorded_json():
    data = json.loads((FIX / "greenhouse_sample.json").read_text())
    src = GreenhouseSource("examplecorp", get_json=lambda url, params=None: data)
    jobs = list(src.fetch())
    assert [j.source_id for j in jobs] == ["examplecorp:1001", "examplecorp:1003"]  # SF dropped, remote-CA kept
    assert src.skipped_non_canada == 1
    n = normalize(jobs[0])
    assert (n.city, n.province, n.work_mode, n.salary_min, n.salary_unit) == ("Toronto", "ON", "hybrid", 70000, "year")
    assert "Strong SQL skills" in n.description and "<" not in n.description


def test_lever_adapter_with_recorded_json():
    data = json.loads((FIX / "lever_sample.json").read_text())
    src = LeverSource("examplemfg", "Example Mfg", get_json=lambda url, params=None: data)
    jobs = list(src.fetch())
    assert len(jobs) == 1 and jobs[0].title == "Mechanical Designer" and src.skipped_non_canada == 1
    n = normalize(jobs[0])
    assert (n.city, n.work_mode, n.salary_min, n.salary_unit) == ("Mississauga", "onsite", 38, "hour")


def test_slack_digest_formatting_and_logging_without_webhook():
    text = format_digest("Ana", [{"title": "Data Analyst", "company": "Rideau", "city": "Ottawa",
                                  "work_mode": "hybrid", "fit_label": "strong", "reason": "3 of 3 skills"}], 33)
    assert "1 matches from 33 jobs" in text and "[Strong] Data Analyst at Rideau (Ottawa)" in text
    assert "not a hiring probability" in text
    assert "We checked 12 jobs" in format_digest("Ben", [], 12)
    assert send(text) == {"sent": False, "logged": True}


def test_failure_alert_formatting():
    from types import SimpleNamespace

    from ingest.alerts.slack import format_failure_alert

    ok = SimpleNamespace(source="fixture", status="ok", error=None)
    bad = SimpleNamespace(source="lever:spotify", status="failed", error="HTTPStatusError: 503")
    assert format_failure_alert([ok]) is None
    text = format_failure_alert([ok, bad])
    assert text.startswith("AutoCV Calibrada ingest: 1 of 2 sources failed")
    assert "• lever:spotify: HTTPStatusError: 503" in text and "never counts as a miss" in text
