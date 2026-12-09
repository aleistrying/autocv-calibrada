"""Per-user ingest queries: dedupe across users, the round-robin cap, title + place matching."""

from ingest.contracts import RawPosting
from ingest.queries import SearchQuery, build_plan, query_matches


def test_query_plan_dedupes_across_users_and_caps_round_robin():
    per_user = {
        1: (["Data Analyst", "BI Developer", "Reporting Analyst"], ["Ottawa, ON"]),
        2: (["data analyst", "Mechanical Engineer"], ["ottawa, on"]),  # same first query as user 1
        3: (["Paralegal"], []),
    }
    plan = build_plan(per_user, cap=4)
    assert [(q.title, q.place) for q in plan.queries] == [
        ("Data Analyst", "Ottawa, ON"), ("Paralegal", None), ("BI Developer", "Ottawa, ON"),
        ("Mechanical Engineer", "ottawa, on")]
    assert plan.dropped == 1  # Reporting Analyst: every user got a query before anyone got a third
    assert plan.summary() == {"queries_count": 4, "queries_dropped": 1, "users_count": 3}


def test_query_matching_by_title_and_place():
    q = SearchQuery("Data Analyst", "Ottawa, ON")
    assert query_matches(q, "Senior Data Analyst", "Ottawa, ON (Hybrid)")
    assert query_matches(q, "Data Analyst, Public Health", "Remote (Canada)")
    assert not query_matches(q, "Data Analyst", "Toronto, ON")
    assert not query_matches(q, "Data Scientist", "Ottawa, ON")
    plan = build_plan({1: (["Paralegal"], [])}, cap=5)
    assert plan.matches(RawPosting(source="x", source_id="1", title="Paralegal", company="c"))
