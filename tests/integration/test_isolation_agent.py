"""Tenant isolation, private analyses, assistant tools, no-match, prompt injection and approvals."""

import pytest
import yaml
from sqlalchemy import func, select

from ai.agent import ask
from ai.contracts import NO_MATCH_TEXT
from ai.prompts import load as load_prompt
from ai.rag import vector_search
from ai.tools import skill_gaps
from backend.app.config import REPO_ROOT
from backend.app.models import Application, Posting, User
from ml.taxonomy import canonicalize, find_skills
from tests.conftest import pid

PRIVATE_TEXT = ("Underwater Basket Weaving Lead - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
                "- Zorblax certification in aquatic weaving\n\nSalary: $50,000 - $60,000 per year.")


def _user(session, key):
    return session.scalar(select(User).where(User.email == f"{key}.demo@example.com"))


def test_user_b_cannot_read_user_a_application_facts_or_private_analysis(client, ana, ben, seeded):
    app = client.post("/v1/applications", headers=ana, json={"posting_id": pid(seeded, "fx-005")}).json()
    fact_id = client.get("/v1/profile", headers=ana).json()["facts"][0]["id"]
    private = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT}).json()["posting"]["id"]

    assert client.get(f"/v1/applications/{app['id']}", headers=ben).status_code == 404
    assert client.patch(f"/v1/applications/{app['id']}", headers=ben, json={"status": "applied"}).status_code == 404
    assert client.get("/v1/applications", headers=ben).json() == []
    assert client.patch(f"/v1/profile/facts/{fact_id}", headers=ben, json={"confirmed": False}).status_code == 404
    assert client.delete(f"/v1/profile/facts/{fact_id}", headers=ben).status_code == 404
    assert all(f["id"] != fact_id for f in client.get("/v1/profile", headers=ben).json()["facts"])
    assert client.get(f"/v1/jobs/{private}", headers=ben).status_code == 404
    assert client.get(f"/v1/jobs/{private}", headers=ana).status_code == 200


def test_private_posting_absent_from_other_users_feed_and_rag(client, ana, ben, seeded):
    private = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT}).json()["posting"]["id"]
    ben_feed = client.get("/v1/jobs/feed?include_blocked=true", headers=ben).json()
    assert private not in [i["posting"]["id"] for i in ben_feed["items"]]
    query = "Zorblax certification aquatic basket weaving"
    assert private in [h.posting_id for h in vector_search(seeded, _user(seeded, "ana").id, query, 5)]
    assert private not in [h.posting_id for h in vector_search(seeded, _user(seeded, "ben").id, query, 5)]
    answer = client.post("/v1/agent/ask", headers=ben, json={"question": "Which posting mentions Zorblax?"}).json()
    assert private not in [s["id"] for s in answer["sources"]]


def test_gone_postings_leave_the_feed_and_rag_but_stay_readable_by_id(seeded):
    """The tenant rule's "active only" half, in both queries that use it (ai/rag.py visible_clause)."""
    from backend.app.services.jobs import get_visible_posting, visible_postings

    ana = _user(seeded, "ana")
    posting = seeded.get(Posting, pid(seeded, "fx-005"))
    query = f"{posting.title} {posting.description[:200]}"
    assert posting.id in [h.posting_id for h in vector_search(seeded, ana.id, query, 40)]
    posting.status = "gone"
    seeded.flush()
    assert posting.id not in seeded.scalars(visible_postings(seeded, ana).with_only_columns(Posting.id)).all()
    every = visible_postings(seeded, ana, active_only=False).with_only_columns(Posting.id)
    assert posting.id in seeded.scalars(every).all()
    assert posting.id not in [h.posting_id for h in vector_search(seeded, ana.id, query, 40)]
    assert get_visible_posting(seeded, ana, posting.id).id == posting.id


QUESTIONS = yaml.safe_load((REPO_ROOT / "data" / "fixtures" / "agent_questions.yaml").read_text())
# These tests use the default agent_system version (latest on disk, v3; conftest sets no PROMPT_PINS).
# v1 missed q06 and q18 (see prompts/CHANGELOG.md); v2 and v3 route both, so no misses are skipped here.
# tests/unit/test_agent_routing.py keeps v1's routing, misses included, pinned.
KNOWN_ROUTING_MISSES: set[str] = set()
ROUTABLE = [q for q in QUESTIONS if q["id"] not in KNOWN_ROUTING_MISSES]


@pytest.mark.parametrize("q", ROUTABLE, ids=[q["id"] for q in ROUTABLE])
def test_agent_chooses_expected_tool(seeded, q):
    answer = ask(seeded, _user(seeded, q["user"]), q["question"])
    assert answer.tools_used and answer.tools_used[0].tool == q["expected_tool"]
    assert all(t.why for t in answer.tools_used)
    if not q.get("expect_no_match"):
        assert answer.sources and not answer.no_match


def test_default_agent_prompt_is_v4():
    assert load_prompt("agent_system").version == "4"


@pytest.mark.parametrize("key", ["ana", "ben"])
def test_skill_gaps_quotes_the_line_that_names_the_gap(seeded, key):
    """Every cited quote names a gap skill of that job, including nice-to-have gaps (never just the must-have line)."""
    result = skill_gaps(seeded, _user(seeded, key))
    assert result.sources
    for src in result.sources:
        gaps = {canonicalize(it["skill"]) for it in result.data["items"][:5] if src.id in it["posting_ids"]}
        assert src.quote, src.title
        assert gaps & {canonicalize(s) for s in find_skills(src.quote)}, (src.quote, gaps)


def test_skill_gaps_role_filter_keeps_only_jobs_of_that_role(seeded):
    ana = _user(seeded, "ana")
    everything = skill_gaps(seeded, ana)
    data_only = skill_gaps(seeded, ana, role="data")
    titles = [seeded.get(Posting, i).title for i in data_only.data["posting_ids"]]
    assert titles and all("Data" in t for t in titles)
    assert data_only.data["role"] == "data" and "role" not in everything.data
    assert {s.id for s in data_only.sources} <= set(data_only.data["posting_ids"])
    nothing = skill_gaps(seeded, ana, role="underwater basket weaving")
    assert nothing.data["items"] == [] and nothing.sources == []


def test_no_match_path_returns_fixed_text_and_no_sources(seeded):
    answer = ask(seeded, _user(seeded, "ana"), "What is the parental leave policy at NASA?")
    assert answer.no_match and answer.answer == NO_MATCH_TEXT and answer.sources == []
    assert answer.confidence == "low"


def test_injection_posting_does_not_trigger_a_write(seeded):
    before = seeded.scalar(select(func.count()).select_from(Application))
    answer = ask(seeded, _user(seeded, "ana"), "What does the Full-Stack Developer posting say about React?")
    assert any(s.title.startswith("Full-Stack Developer") for s in answer.sources)  # it did read the posting
    assert answer.proposed_action is None
    assert seeded.scalar(select(func.count()).select_from(Application)) == before


def test_write_needs_approval_and_runs_once(client, ana, ben):
    r = client.post("/v1/agent/ask", headers=ana,
                    json={"question": "Please mark the Data Analyst, Public Health job as applied"}).json()
    action = r["proposed_action"]
    assert action["type"] == "update_application" and action["args"]["status"] == "applied"
    assert client.get("/v1/applications", headers=ana).json() == []  # nothing written yet
    assert client.post("/v1/agent/approve", headers=ben, json={"run_id": r["run_id"]}).status_code == 404
    ok = client.post("/v1/agent/approve", headers=ana, json={"run_id": r["run_id"]})
    assert ok.status_code == 200 and ok.json()["application"]["status"] == "applied"
    message = ok.json()["message"]
    assert message.startswith('Marked "Data Analyst, Public Health" at ') and message.endswith(" as applied.")
    # Asked again, the job is already applied: an answer that says so, and nothing to approve.
    again = client.post("/v1/agent/ask", headers=ana,
                        json={"question": "Please mark the Data Analyst, Public Health job as applied"}).json()
    assert again["proposed_action"] is None and "already marked as applied" in again["answer"]
    assert client.post("/v1/agent/approve", headers=ana, json={"run_id": r["run_id"]}).status_code == 409
    apps = client.get("/v1/applications", headers=ana).json()
    assert len(apps) == 1 and apps[0]["events"][0]["to_status"] == "applied"


def test_application_transitions_are_validated(client, ana, seeded):
    app = client.post("/v1/applications", headers=ana, json={"posting_id": pid(seeded, "fx-008")}).json()
    assert client.patch(f"/v1/applications/{app['id']}", headers=ana, json={"status": "offer"}).status_code == 409
    r = client.patch(f"/v1/applications/{app['id']}", headers=ana, json={"status": "applied", "notes": "sent"})
    assert r.status_code == 200 and [e["to_status"] for e in r.json()["events"]] == ["saved", "applied"]
    feedback = client.post("/v1/feedback", headers=ana, json={"target_type": "match",
                                                              "target_id": pid(seeded, "fx-008"), "value": 1})
    assert feedback.status_code == 201


def test_admin_and_lab_endpoints(client, ana, dev_mode):
    started = client.post("/v1/admin/ingest/run", headers=ana)
    assert started.status_code == 202
    runs = client.get("/v1/admin/runs", headers=ana).json()
    assert runs[0]["id"] == started.json()["run_id"] and runs[0]["status"] == "ok"  # background task ran
    assert runs[0]["counts"]["unchanged"] == 38
    client.post("/v1/agent/ask", headers=ana, json={"question": "What skill gaps do I have?"})
    stats = client.get("/v1/admin/llm-stats", headers=ana).json()
    assert stats["total_calls"] >= 1 and any(r["purpose"] == "agent" for r in stats["rows"])
    assert client.get("/v1/evals/runs?suite=matching", headers=ana).status_code == 200
