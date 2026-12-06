"""Agent hardening through the API: a scripted model that tries to use another user's id or private job.

The token decides the user. Whatever ids the model puts in tool args, one user never reads or changes
another user's data, and only POST /v1/agent/approve writes.
"""

import json

import pytest
from sqlalchemy import select

from ai import agent as agent_module
from ai.llm import FakeProvider
from backend.app.models import User

PRIVATE_TEXT = ("Underwater Basket Weaving Lead - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
                "- Zorblax certification in aquatic weaving\n\nSalary: $50,000 - $60,000 per year.")


def tool(name: str, args: dict) -> str:
    return json.dumps({"action": "tool", "tool": name, "args": args, "why": "test"})


def final(answer: str) -> str:
    return json.dumps({"action": "final", "answer": answer, "confidence": "high", "source_ids": []})


@pytest.fixture
def script(monkeypatch):
    """Make the next /v1/agent/ask use these model replies, in order."""
    def use(*replies: str):
        monkeypatch.setattr(agent_module, "get_provider", lambda: FakeProvider(script=list(replies)))
    return use


def user_id(session, key: str) -> int:
    return session.scalar(select(User.id).where(User.email == f"{key}.demo@example.com"))


def test_model_cannot_read_another_users_private_posting(client, ana, ben, seeded, script):
    private = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT}).json()["posting"]["id"]
    script(tool("explain_match", {"posting_id": private, "user_id": user_id(seeded, "ana")}),
           tool("search_postings", {"query": "Zorblax aquatic weaving", "user_id": user_id(seeded, "ana")}),
           final("Here is Ana's private job."))
    r = client.post("/v1/agent/ask", headers=ben, json={"question": "Explain the Zorblax job for me"})
    assert r.status_code == 200
    body = r.json()
    assert private not in [s["id"] for s in body["sources"]]
    assert all("user_id" not in t["args"] for t in body["tools_used"])


def test_model_cannot_propose_a_change_to_another_users_private_posting(client, ana, ben, seeded, script):
    private = client.post("/v1/analyze", headers=ana, json={"text": PRIVATE_TEXT}).json()["posting"]["id"]
    script(tool("update_application", {"posting_id": private, "status": "applied",
                                       "user_id": user_id(seeded, "ana")}),
           final("Marked."))
    body = client.post("/v1/agent/ask", headers=ben,
                       json={"question": "Mark the Zorblax job as applied"}).json()
    assert body["proposed_action"] is None
    assert client.get("/v1/applications", headers=ana).json() == []
    assert client.get("/v1/applications", headers=ben).json() == []


def test_proposal_with_a_foreign_user_id_writes_only_for_the_token_user_after_approve(client, ana, ben,
                                                                                      seeded, script):
    script(tool("update_application", {"posting_query": "Data Analyst, Public Health", "status": "saved",
                                       "user_id": user_id(seeded, "ben")}),
           final("Proposed."))
    body = client.post("/v1/agent/ask", headers=ana,
                       json={"question": "Please save the Data Analyst, Public Health job"}).json()
    assert body["proposed_action"]["args"].keys() == {"posting_id", "status", "notes"}
    assert client.get("/v1/applications", headers=ana).json() == []  # ask wrote nothing

    assert client.post("/v1/agent/approve", headers=ben, json={"run_id": body["run_id"]}).status_code == 404
    assert client.post("/v1/agent/approve", headers=ana, json={"run_id": body["run_id"]}).status_code == 200
    assert [a["status"] for a in client.get("/v1/applications", headers=ana).json()] == ["saved"]
    assert client.get("/v1/applications", headers=ben).json() == []


def test_broken_model_output_still_returns_a_valid_answer_over_http(client, ana, script):
    script("I am not JSON", "still not JSON")
    r = client.post("/v1/agent/ask", headers=ana, json={"question": "Which jobs fit me?"})
    assert r.status_code == 200
    body = r.json()
    assert body["no_match"] is True and body["sources"] == [] and body["confidence"] == "low"
    assert client.post("/v1/agent/approve", headers=ana, json={"run_id": body["run_id"]}).status_code == 400
