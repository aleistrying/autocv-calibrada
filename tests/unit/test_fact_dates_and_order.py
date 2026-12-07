"""Fact dates read from the evidence quote, and the Profile's fact order (services/fact_dates.py, fact_order.py)."""

from dataclasses import dataclass
from datetime import date

import pytest

from backend.app.services.fact_dates import FactDates, dates_from_quote, fill_missing
from backend.app.services.fact_order import KIND_ORDER, count_match_uses, sort_facts, span_years
from backend.app.services.preferences_suggest import clean_title, title_matches


@pytest.mark.parametrize(("quote", "kind", "expected"), [
    # Ranges, with and without months, in the separators CVs use.
    ("Data Analyst, Acme · Jun 2021 - Present", "experience", FactDates(date(2021, 6, 1))),
    ("Analyst 2019–2023", "experience", FactDates(date(2019, 1, 1), date(2023, 1, 1))),
    ("03/2020 to 06/2022", "experience", FactDates(date(2020, 3, 1), date(2022, 6, 1))),
    ("2020-03 – 2022-06", "experience", FactDates(date(2020, 3, 1), date(2022, 6, 1))),
    ("January 2018 — Dec 2019", "experience", FactDates(date(2018, 1, 1), date(2019, 12, 1))),
    ("Team lead since 2021", "experience", FactDates(date(2021, 1, 1))),
    # Education: one year is the graduation year; a range is the span.
    ("Bachelor of Science in Statistics, Example University (fictional), 2021", "education",
     FactDates(end_date=date(2021, 1, 1))),
    ("BEng, Mechanical Engineering, 2015 - 2019", "education", FactDates(date(2015, 1, 1), date(2019, 1, 1))),
    # Licences and permits: expiry -> valid_until (last day of that month), issue -> start.
    ("Microsoft Certified: Power BI (expired June 2025)", "licence", FactDates(valid_until=date(2025, 6, 30))),
    ("PEng, issued Mar 2019, expires 2027", "licence", FactDates(date(2019, 3, 1), valid_until=date(2027, 12, 31))),
    ("AWS Certified Cloud Practitioner 2023", "licence", FactDates(date(2023, 1, 1))),
    ("Open work permit valid until Sep 2027", "authorization", FactDates(valid_until=date(2027, 9, 30))),
    # Nothing that looks like a date: numbers that are not years, plain lines, empty quotes.
    ("Wrote SQL against a 40-table warehouse for 4 years", "skill", FactDates()),
    ("Permanent resident of Canada.", "authorization", FactDates()),
    (None, "experience", FactDates()),
    # An end before the start is a typo, not a span: keep the start only.
    ("2023 - 2019", "experience", FactDates(date(2023, 1, 1))),
])
def test_dates_from_quote(quote, kind, expected):
    assert dates_from_quote(quote, kind) == expected


def test_fill_missing_never_overwrites_the_users_dates():
    given = {"evidence_quote": "2019 - 2023", "start_date": date(2018, 5, 1), "end_date": None, "valid_until": None}
    out = fill_missing(given, "experience")
    assert out["start_date"] == date(2018, 5, 1)  # the user's own date wins
    assert out["end_date"] == date(2023, 1, 1)  # an empty field is filled from the quote


def test_span_years_counts_months_and_open_ends():
    today = date(2026, 12, 6)
    assert span_years(date(2019, 1, 1), date(2022, 1, 1), today) == 3
    assert span_years(date(2025, 12, 1), None, today) == 1  # ongoing: up to today
    assert span_years(None, date(2020, 1, 1), today) is None


@dataclass
class F:  # the Fact columns the sort reads
    id: int
    kind: str
    value: str
    years: float | None = None
    level: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    valid_until: date | None = None


TODAY = date(2026, 12, 6)


def test_groups_come_in_the_documented_kind_order():
    facts = [F(i, k, k) for i, k in enumerate(reversed(KIND_ORDER))]
    assert [f.kind for f in sort_facts(facts, {}, TODAY)] == KIND_ORDER
    assert KIND_ORDER[:5] == ["experience", "education", "licence", "authorization", "language"]  # can gate a job


def test_within_a_group_uses_then_current_then_years_then_recency_then_level_then_name():
    facts = [
        F(1, "skill", "zeta", years=1),
        F(2, "skill", "asked often", years=1),
        F(3, "skill", "many years", years=6),
        F(4, "skill", "expired", years=9, valid_until=date(2025, 1, 1)),
        F(5, "skill", "alpha", years=1),
        F(6, "skill", "advanced", years=1, level=3),
    ]
    order = [f.value for f in sort_facts(facts, {2: 5}, TODAY)]
    assert order == ["asked often", "many years", "advanced", "alpha", "zeta", "expired"]


def test_experience_years_come_from_the_dates_and_recent_beats_old():
    facts = [
        F(1, "experience", "Old long job", start_date=date(2010, 1, 1), end_date=date(2014, 1, 1)),  # 4 yrs
        F(2, "experience", "Current job", start_date=date(2022, 12, 1)),  # 4 yrs, ongoing
        F(3, "experience", "Short job", start_date=date(2021, 1, 1), end_date=date(2022, 1, 1)),
    ]
    assert [f.value for f in sort_facts(facts, {}, TODAY)] == ["Current job", "Old long job", "Short job"]


def test_count_match_uses_kind_by_kind():
    facts = [F(1, "skill", "SQL"), F(2, "language", "french"), F(3, "licence", "EIT"), F(4, "domain", "healthcare"),
             F(5, "education", "bachelor"), F(6, "experience", "Analyst")]
    reqs = [
        {"must_skills": ["sql"], "languages_preferred": ["french"], "education_min": "bachelor"},
        {"nice_skills": ["SQL"], "licences_required": ["EIT (Engineer-in-Training)"], "years_experience_min": 2},
        {"domain": ["Healthcare"]},
        None,  # a posting whose requirements were never extracted counts for nothing
    ]
    assert count_match_uses(facts, reqs) == {1: 2, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1}


def test_title_helpers():
    assert clean_title("Data Analyst, Public Health") == "Data Analyst"
    assert clean_title("Junior Software Developer (Python)") == "Junior Software Developer"
    assert clean_title("CNC Machinist / Programmer") == "CNC Machinist"
    assert title_matches("Data Analyst", "Insurance Data Analyst")
    assert not title_matches("Data Analyst", "Data Scientist")
