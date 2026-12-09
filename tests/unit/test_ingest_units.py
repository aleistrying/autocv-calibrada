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


def test_slack_digest_payload_has_header_cards_and_text_fallback():
    from ingest.alerts.slack import digest_payload, fit_bar

    items = [{"title": "Data Analyst", "company": "Rideau", "city": "Ottawa", "work_mode": "hybrid",
              "fit_label": "strong", "fit": 0.84, "url": "https://example.com/1", "missing": [],
              "reason": "You have 3 of 3 must-have skills"},
             {"title": "CAD Technician", "company": "Don Valley", "city": "Toronto", "work_mode": "onsite",
              "fit_label": "possible", "fit": 0.5, "url": None, "missing": ["revit", "gd&t", "bim", "civil 3d"],
              "reason": "You have 1 of 2 must-have skills"}]
    payload = digest_payload("Ana", items, 33)
    assert payload["text"].startswith("AutoCV Calibrada for Ana: 2 matches from 33 jobs checked.")
    header = payload["blocks"][0]
    assert header["type"] == "header" and header["text"]["text"] == "Daily digest for Ana"
    assert "2 jobs worth a look" in payload["blocks"][2]["text"]["text"]
    strong, possible = payload["attachments"]
    assert strong["color"] != possible["color"]
    card = strong["blocks"][0]
    assert "<https://example.com/1|Data Analyst>" in card["text"]["text"] and "*Strong*" in card["text"]["text"]
    assert card["accessory"]["url"] == "https://example.com/1"
    card2 = possible["blocks"][0]
    assert "accessory" not in card2  # no URL, no button
    assert "Missing: revit, gd&t, bim" in card2["text"]["text"] and "civil 3d" not in card2["text"]["text"]
    assert possible["blocks"][-1]["type"] == "context"  # the footer sits on the last card
    assert fit_bar(0.84) == ":large_green_square:" * 4 + ":white_large_square:"
    assert fit_bar(0.5, "possible").count(":large_yellow_square:") == 2 and fit_bar(1.4).count("green") == 5


def test_slack_digest_payload_when_nothing_matched():
    from ingest.alerts.slack import digest_payload

    payload = digest_payload("Ben", [], 12)
    assert "attachments" not in payload and payload["blocks"][0]["text"]["text"] == "Daily digest for Ben"
    assert "We checked 12 jobs" in payload["text"]


def test_every_ats_adapter_shares_the_base_health_and_canada_filter():
    """ingest/sources/base.py: one health check (reports, never raises) and one Canada filter for all four boards."""
    from ingest.sources.ashby import AshbySource
    from ingest.sources.base import AtsSource
    from ingest.sources.greenhouse import GreenhouseSource
    from ingest.sources.lever import LeverSource
    from ingest.sources.smartrecruiters import SmartRecruitersSource

    def down(url, params):
        raise ConnectionError("board is down")

    for cls in (GreenhouseSource, LeverSource, AshbySource, SmartRecruitersSource):
        src = cls("acme", get_json=down)
        assert isinstance(src, AtsSource)
        assert src.health() == {"source": src.name, "ok": False, "error": "board is down"}
    ok = GreenhouseSource("acme", get_json=lambda url, params: {"jobs": [{}, {}]})
    assert ok.health() == {"source": "greenhouse:acme", "ok": True, "jobs": 2}
    assert LeverSource("acme", get_json=lambda url, params: [{}]).health()["jobs"] == 1
    assert SmartRecruitersSource("acme", get_json=lambda url, params: {"totalFound": 7}).health()["jobs"] == 7
