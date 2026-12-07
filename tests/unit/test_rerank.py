"""AI re-rank (beta, opt-in): the pure parts. Ordering rule, redacted inputs, quote check, fake judge, prompt."""

import json

from ai import fake_llm
from ai.llm import FakeProvider, build_request
from ai.rerank import (
    PROMPT_NAME,
    RerankVerdict,
    ai_order,
    judge,
    posting_input,
    profile_summary,
    quote_in_posting,
)
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView


def _profile(**kw) -> ProfileView:
    facts = [FactView(id=1, kind="skill", value="python", level=3, evidence_quote="Python daily at ACME, a@b.com"),
             FactView(id=2, kind="skill", value="sql"),
             FactView(id=3, kind="education", value="diploma"),
             FactView(id=4, kind="experience", value="Data analyst", years=2.0)]
    return ProfileView(user_id=1, facts=facts, target_titles=["Data Analyst"], locations=["Toronto"], **kw)


def _posting(pid: int = 7, title: str = "Junior Data Analyst", desc: str | None = None,
             must: list[str] | None = None) -> PostingView:
    desc = desc if desc is not None else ("We are hiring a Junior Data Analyst.\nRequirements:\n"
                                          "- Strong SQL and Python skills\n- Power BI is an asset\n")
    return PostingView(id=pid, title=title, company="Acme", description=desc, city="Toronto",
                       requirements=Requirements(must_skills=must if must is not None else ["sql", "python"],
                                                 nice_skills=["power bi"]))


# ------------------------------------------------------------------ ordering rule
def test_ai_order_sorts_judged_items_and_keeps_failed_ones_in_their_rules_slot():
    rules = ["a", "b", "c", "d", "e"]
    scores = {"a": 10, "b": None, "c": 90, "d": 50, "e": None}  # None = the judge failed for that job
    assert ai_order(rules, scores) == ["c", "b", "d", "a", "e"]


def test_ai_order_breaks_ties_by_the_rules_order():
    assert ai_order(["a", "b", "c"], {"a": 40, "b": 70, "c": 70}) == ["b", "c", "a"]


def test_ai_order_with_no_judgments_is_the_rules_order():
    assert ai_order(["a", "b", "c"], {}) == ["a", "b", "c"]


# ------------------------------------------------------------------ inputs
def test_profile_summary_is_redacted_and_leaves_evidence_quotes_out():
    profile = _profile()
    profile.facts.append(FactView(id=9, kind="skill", value="reach me at someone@example.com"))
    text = profile_summary(profile)
    assert "someone@example.com" not in text and "[EMAIL]" in text
    assert "ACME" not in text  # evidence quotes are never sent
    data = json.loads(text)
    assert data["target_titles"] == ["Data Analyst"] and "python" in json.dumps(data["skills"])


def test_profile_summary_changes_when_preferences_change():
    assert profile_summary(_profile()) != profile_summary(_profile(min_salary_cad=60000))


def test_posting_input_has_requirements_without_evidence_and_a_trimmed_description():
    long = "x" * 10_000
    data = json.loads(posting_input(_posting(desc=long)))
    assert data["requirements"]["must_skills"] == ["sql", "python"] and "evidence" not in data["requirements"]
    assert len(data["description"]) < 4000


def test_quote_must_be_copied_from_the_posting():
    p = _posting()
    assert quote_in_posting("strong  SQL and python skills", p)  # case and spacing are ignored
    assert quote_in_posting("Junior Data Analyst", p)  # the title counts
    assert not quote_in_posting("10 years of Rust", p)
    assert not quote_in_posting("", p)


# ------------------------------------------------------------------ judge (fake provider)
def test_fake_judge_is_deterministic_valid_and_quotes_the_posting():
    profile, posting = _profile(), _posting()
    a = judge(profile_summary(profile), posting, provider=FakeProvider())
    b = judge(profile_summary(profile), posting, provider=FakeProvider())
    assert isinstance(a, RerankVerdict) and a == b
    assert 0 <= a.score <= 100 and a.reason and quote_in_posting(a.quote, posting)


def test_fake_judge_ranks_an_on_target_job_above_an_off_target_one():
    summary = profile_summary(_profile())
    on = judge(summary, _posting(), provider=FakeProvider())
    off = judge(summary, _posting(8, "Senior Welder", "Welding of steel frames.\nMIG and TIG required.",
                                  must=["welding"]), provider=FakeProvider())
    assert on.score > off.score


def test_a_reply_quoting_text_not_in_the_posting_is_a_failure():
    bad = json.dumps({"score": 99, "reason": "Great fit", "quote": "Unlimited vacation and a pony"})
    assert judge(profile_summary(_profile()), _posting(), provider=FakeProvider(script=[bad])) is None


def test_an_unparseable_reply_is_a_failure_not_a_crash():
    assert judge(profile_summary(_profile()), _posting(),
                 provider=FakeProvider(script=["not json", "still not json"])) is None


def test_prompt_v1_renders_both_inputs():
    req = build_request(PROMPT_NAME, {"profile": "PROFILE-X", "posting": "POSTING-Y"}, RerankVerdict)
    assert req.prompt_version == "1" and "PROFILE-X" in req.user and "POSTING-Y" in req.user
    assert "0-100" in req.system or "0 to 100" in req.system


def test_fake_rule_is_registered_for_the_prompt():
    reply = json.loads(fake_llm.respond(build_request(
        PROMPT_NAME, {"profile": profile_summary(_profile()), "posting": posting_input(_posting())}, RerankVerdict)))
    assert set(reply) == {"score", "reason", "quote"}


def test_wide_extras_keeps_on_target_weak_jobs_best_direction_first_and_respects_room():
    from types import SimpleNamespace

    from backend.app.services.rerank import wide_extras

    def row(pid, title, fit, eligibility="PASS"):
        p = SimpleNamespace(id=pid, title=title, company="Acme", description="x", city=None, province=None,
                            country="CA", location_text=None, work_mode="unknown", salary_min=None, salary_max=None,
                            salary_unit="unknown", salary_currency=None, published_at=None, deadline=None,
                            status="active",
                            requirements=None, content_hash=str(pid))
        return p, SimpleNamespace(fit=fit, eligibility=eligibility)

    profile = _profile().model_copy(update={"target_titles": ["Machine Learning Intern"]})
    weak = [row(1, "Account Executive", 0.4), row(2, "Machine Learning Intern", 0.1), row(3, "ML Engineer Intern", 0.3)]
    got = wide_extras(profile, weak, room=5, min_direction=0.5)
    ids = [p.id for p, _ in got]
    assert set(ids) == {2, 3}  # the two ML internships; the account executive is off target
    assert len(wide_extras(profile, weak, room=1, min_direction=0.0)) == 1
    assert wide_extras(profile.model_copy(update={"target_titles": []}), weak, room=5, min_direction=0.0) == []
    # A FAIL row (include_blocked=true puts them in the feed) is never an extra, however on target.
    blocked = [row(4, "Machine Learning Intern", 0.9, eligibility="FAIL")]
    assert wide_extras(profile, blocked + weak, room=5, min_direction=0.0)[0][0].id != 4
    assert 4 not in {p.id for p, _ in wide_extras(profile, blocked + weak, room=5, min_direction=0.0)}
