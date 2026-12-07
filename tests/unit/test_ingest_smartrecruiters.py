"""SmartRecruiters adapter: list + one detail request per posting, archived as one document (no network)."""

import json
from datetime import date
from pathlib import Path

from ingest.normalize import normalize
from ingest.pipeline import _prefix
from ingest.sources import archive
from ingest.sources.smartrecruiters import SmartRecruitersSource, sr_location

FIX = Path(__file__).resolve().parents[1] / "fixtures"
SAMPLE = json.loads((FIX / "smartrecruiters_sample.json").read_text())
DAY = date(2026, 12, 6)


def fake_api(page_size: int = 100):
    """Answers the list (paged by `page_size`) and the detail URLs from the saved sample; records every call."""
    calls = []

    def get_json(url, params=None):
        calls.append((url, dict(params or {})))
        if url.endswith("/postings"):
            offset = (params or {}).get("offset", 0)
            content = SAMPLE["list"]["content"][offset:offset + page_size]
            return {**SAMPLE["list"], "offset": offset, "content": content}
        return SAMPLE["details"][url.rsplit("/", 1)[1]]

    return get_json, calls


def test_lists_canada_then_reads_each_detail_and_keeps_canadian_jobs():
    get_json, calls = fake_api()
    src = SmartRecruitersSource("ExampleHotels", get_json=get_json)
    jobs = {j.title: j for j in src.fetch()}
    assert calls[0][1]["country"] == "ca"  # the list is asked for Canada only
    assert len(calls) == 1 + 3  # one list page, one detail per posting
    assert sorted(jobs) == ["Front Desk Agent", "Laboratory Technician"] and src.skipped_non_canada == 1
    desk = jobs["Front Desk Agent"]
    assert desk.source_id == "ExampleHotels:900000000000001" and desk.company == "Example Hotels"
    assert desk.url.endswith("900000000000001-front-desk-agent") and desk.published_at.tzinfo is not None
    assert desk.description_html.index("Welcome guests") < desk.description_html.index("A mountain resort")


def test_pages_through_the_list():
    get_json, calls = fake_api(page_size=2)
    assert len(list(SmartRecruitersSource("ExampleHotels", get_json=get_json).fetch())) == 2
    assert [c[1].get("offset") for c in calls if c[0].endswith("/postings")] == [0, 2]


def test_max_postings_caps_the_detail_requests():
    get_json, calls = fake_api(page_size=1)
    src = SmartRecruitersSource("ExampleHotels", get_json=get_json, max_postings=1)
    assert [j.title for j in src.fetch()] == ["Front Desk Agent"]
    assert len(calls) == 2


def test_normalizes_location_pay_and_work_mode():
    get_json, _ = fake_api()
    rows = {n.title: n for n in map(normalize, SmartRecruitersSource("ExampleHotels", get_json=get_json).fetch())}
    desk, lab = rows["Front Desk Agent"], rows["Laboratory Technician"]
    assert (desk.province, desk.country) == ("AB", "CA")
    assert (desk.salary_min, desk.salary_unit) == (19.5, "hour")
    assert (lab.city, lab.province, lab.work_mode) == ("Mississauga", "ON", "hybrid")
    assert sr_location({"city": "Mississauga", "region": "ON", "country": "ca"}) == "Mississauga, ON, Canada"


def test_list_and_details_are_archived_together_and_replay_offline(tmp_path):
    get_json, _ = fake_api()
    live = SmartRecruitersSource("ExampleHotels", get_json=get_json,
                                 on_payload=archive.saver("smartrecruiters:ExampleHotels", DAY, tmp_path))
    first = [j.source_id for j in live.fetch()]
    path = archive.payload_path("smartrecruiters:ExampleHotels", DAY, tmp_path)
    replay = SmartRecruitersSource("ExampleHotels", get_json=archive.replay_get_json(path))
    assert [j.source_id for j in replay.fetch()] == first
    assert _prefix(replay) == ("smartrecruiters", "ExampleHotels:")
