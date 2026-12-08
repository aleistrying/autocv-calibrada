"""What the live demo shows with the offline fake provider (QA review 2026-12-07).

The deck's demo runs LLM_PROVIDER=fake, so these rules are what the audience sees: the posting extractor reads a
pasted posting's degree, licence, years and skills; the assistant's suggestion chips answer instead of saying
"couldn't find"; a job list is short lines without raw scores. All postings here are synthetic.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from ai.agent import PROPOSED_TEXT, ask
from ai.fake_llm import job_extract, route_question, sentences
from backend.app.models import Application, Posting, User
from backend.app.schemas import ApplicationCreate
from backend.app.services import jobs as job_service
from backend.app.services.applications import create_or_update
from ingest.contracts import Requirements
from ml.contracts import PostingView, ProfileView
from ml.gates import gate_experience, gate_posted_window

# The posting from the review: a heading on the same line as the first requirements, and two requirements in one
# line ("bilingualism required. Valid G driver's licence.").
PASTED = """Junior Data Analyst - Maple Leaf Logistics (fictional)
Ottawa, ON (Hybrid). $68,000-$78,000 per year.
We need a junior data analyst to build weekly dashboards.
Requirements: SQL, Excel and Tableau. Bachelor's degree in a quantitative field.
French/English bilingualism required. Valid G driver's licence.
2+ years of experience."""


def test_pasted_posting_gives_degree_licence_years_and_skills():
    out = job_extract(PASTED, 4)
    assert out["must_skills"] == ["sql", "excel", "tableau"]
    assert out["education_min"] == "bachelor"
    assert out["years_experience_min"] == 2.0
    assert out["languages_required"] == ["english", "french"]
    assert out["licences_required"] == ["Valid G driver's licence."]
    for field, quote in out["evidence"].items():  # every quote is copied from the posting
        assert quote in PASTED, field


def test_a_heading_alone_on_its_line_still_opens_its_section():
    out = job_extract("Analyst\nRequirements:\n- Python\nNice to have:\n- Tableau", 4)
    assert out["must_skills"] == ["python"] and out["nice_skills"] == ["tableau"]


def test_inline_nice_to_have_heading_keeps_its_skills():
    out = job_extract("Analyst\nRequirements: Python and SQL.\nNice to have: Tableau.", 4)
    assert out["must_skills"] == ["python", "sql"] and out["nice_skills"] == ["tableau"]


@pytest.mark.parametrize("line, licence", [
    ("PMP certification required.", "PMP certification required."),
    ("Must hold a CPA designation.", "a CPA designation."),
    ("Valid Class G licence and a clean driving record.", "Valid Class G licence and a clean driving record."),
])
def test_licences_and_certifications_are_read(line, licence):
    out = job_extract(f"Project Coordinator\nRequirements:\n- Excel\n- {line}", 4)
    assert out["licences_required"] == [licence]


def test_no_licence_required_is_not_a_licence():
    out = job_extract("Clerk\nRequirements:\n- Excel. No driver's licence required.", 4)
    assert out["licences_required"] == [] and out["must_skills"] == ["excel"]


def test_without_a_heading_degree_and_licence_lines_still_count():
    text = "Field Analyst in Ottawa\nYou will visit sites.\nBachelor's degree in engineering.\nValid G licence."
    out = job_extract(text, 4)
    assert out["education_min"] == "bachelor"
    assert out["licences_required"] == ["Valid G licence."]


@pytest.mark.parametrize("years_line, years", [("3+ years of experience.", 3.0), ("At least 5 years in finance.", 5.0),
                                               ("2 to 4 years of SQL work.", 2.0)])
def test_years_are_read_from_any_requirement_sentence(years_line, years):
    out = job_extract(f"Analyst\nRequirements: Excel. {years_line}", 4)
    assert out["years_experience_min"] == years


def test_sentences_keep_abbreviations_whole():
    assert sentences("B.A. Economics or e.g. SQL work. Valid licence.") == ["B.A. Economics or e.g. SQL work",
                                                                         "Valid licence."]
    assert sentences("Must hold P.Eng. Experience with HVAC.") == ["Must hold P.Eng", "Experience with HVAC."]


# ------------------------------------------------------------------ gate wording
def _profile() -> ProfileView:
    return ProfileView(user_id=1, facts=[])


def _posting(title: str = "Data Analyst", requirements: Requirements | None = None, **kwargs) -> PostingView:
    return PostingView(id=1, title=title, company="Example Co (fictional)",
                       requirements=requirements or Requirements(), **kwargs)


def test_entry_title_with_stated_years_says_the_years():
    posting = _posting("Junior Data Analyst", Requirements(years_experience_min=2))
    gate = gate_experience(_profile(), posting)
    assert gate.status == "PASS"
    assert gate.reason == "Entry-level title; asks for 2+ years; an entry-level title never blocks."
    no_years = gate_experience(_profile(), _posting("Junior Data Analyst"))
    assert no_years.reason == "Entry-level role; no years of experience needed."


@pytest.mark.parametrize("age, text", [(0, "Posted today."), (1, "Posted 1 day ago."), (5, "Posted 5 days ago.")])
def test_posted_window_says_today(age, text):
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    gate = gate_posted_window(_profile(), _posting(published_at=now - timedelta(days=age, hours=1)), now)
    assert gate.reason == text


# ------------------------------------------------------------------ assistant chips (seeded demo users)
def _ana(session) -> User:
    return session.scalar(select(User).where(User.email == "ana.demo@example.com"))


def test_chip_why_my_top_job_explains_the_first_feed_job(seeded):
    ana = _ana(seeded)
    top = job_service.get_feed(seeded, ana).items[0].posting
    answer = ask(seeded, ana, "Why is my top job a match?")
    assert not answer.no_match
    assert answer.answer.startswith(f"Your top job, {top.title} at {top.company}:")
    assert [s.id for s in answer.sources] == [top.id]
    assert answer.tools_used[0].tool == "explain_match"


def test_chip_skills_missing_with_no_gaps_says_so(seeded):
    ana = _ana(seeded)
    feed = job_service.get_feed(seeded, ana).items
    no_gap = next(it.posting for it in feed if not it.match.missing_skills)
    create_or_update(seeded, ana, ApplicationCreate(posting_id=no_gap.id, status="saved"))
    answer = ask(seeded, ana, "What skills am I missing for my saved jobs?")
    assert not answer.no_match
    assert answer.answer == "No missing skills for your saved jobs: you have every skill they ask for."
    assert [s.id for s in answer.sources] == [no_gap.id]


def test_chip_skills_missing_with_gaps_names_them(seeded):
    ana = _ana(seeded)
    seeded.query(Application).filter(Application.user_id == ana.id).delete()
    seeded.commit()
    answer = ask(seeded, ana, "What skills am I missing for my saved jobs?")
    assert not answer.no_match and answer.answer.startswith("Skill gaps in ")


def test_jobs_in_ottawa_is_the_radar_list_as_short_lines(seeded):
    ana = _ana(seeded)
    radar = job_service.get_feed(seeded, ana, city="Ottawa").items
    answer = ask(seeded, ana, "Which jobs match me in Ottawa?")
    lines = answer.answer.splitlines()
    assert lines[0].startswith(f"{len(radar)} jobs match you in Ottawa")
    assert len(lines) == len(radar) + 1
    for line, item in zip(lines[1:], radar, strict=True):
        assert line.startswith(f"• {item.posting.title} · {item.posting.company} · ")
        assert line.endswith(item.match.fit_label.capitalize())
    assert "fit 0." not in answer.answer and "fit 1." not in answer.answer
    assert [s.id for s in answer.sources] == [it.posting.id for it in radar]


def test_tool_notes_speak_to_the_user():
    for question in ["Which jobs match me in Ottawa?", "Why is my top job a match?",
                     "What skills am I missing for my saved jobs?", "Save the e-Discovery Analyst job"]:
        why = route_question(question, 4)[2]
        assert why.startswith("You asked"), why
        assert "The user" not in why


def test_a_proposal_says_approve_once(seeded):
    ana = _ana(seeded)
    title = seeded.scalar(select(Posting.title).where(Posting.title == "e-Discovery Analyst"))
    answer = ask(seeded, ana, f"Save the {title} job")
    assert answer.proposed_action is not None
    assert answer.answer.count("Approve") == 1 and answer.answer.endswith(PROPOSED_TEXT)
    assert "approv" not in answer.tools_used[0].why.lower()  # the tool note does not say it a second time
