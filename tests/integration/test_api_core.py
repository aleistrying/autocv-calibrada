"""Health, auth (demo + mocked Google), feed rules, job detail, analyze, profile and uploads."""

from sqlalchemy import select

from backend.app import auth as auth_module
from backend.app.models import Fact, User
from backend.app.services.demo_data import render_docx, render_pdf
from tests.conftest import pid


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["llm_provider"] == "fake"


def test_demo_login_and_me(client, ana):
    me = client.get("/v1/me", headers=ana).json()
    assert me["email"] == "ana.demo@example.com" and me["is_demo"] is True
    assert client.get("/v1/me").status_code == 401
    assert client.get("/v1/me").json()["code"] == "unauthorized"


def test_google_login_with_mocked_verification(client, monkeypatch):
    def fake_verify(token):
        assert token == "a-google-id-token"
        return {"sub": "1234567890", "email": "New.Person@example.com", "email_verified": True, "name": "New Person"}

    monkeypatch.setattr(auth_module, "verify_google_id_token", fake_verify)
    r = client.post("/v1/auth/google", json={"id_token": "a-google-id-token"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "new.person@example.com"
    assert r.json()["user"]["auth_provider"] == "google"
    assert client.get("/v1/auth/config").json()["google_client_id"].endswith("googleusercontent.com")


def test_google_login_rejects_bad_token(client):
    r = client.post("/v1/auth/google", json={"id_token": "definitely-not-a-jwt"})
    assert r.status_code == 401 and r.json()["code"] == "invalid_google_token"


def test_feed_is_capped_never_padded_and_hides_fail(client, ana):
    body = client.get("/v1/jobs/feed", headers=ana).json()
    labels = {i["match"]["fit_label"] for i in body["items"]}
    assert labels <= {"strong", "possible"}  # weak jobs never pad the feed
    assert all(i["match"]["eligibility"] != "FAIL" for i in body["items"])
    assert body["hidden_blocked"] > 0 and body["hidden_weak"] > 0
    assert len(body["items"]) < body["checked_count"] and len(body["items"]) <= 10
    assert body["items"][0]["posting"]["title"].startswith("Data Analyst")
    blocked = client.get("/v1/jobs/feed?include_blocked=true", headers=ana).json()
    assert any(i["match"]["eligibility"] == "FAIL" for i in blocked["items"])


def test_feed_empty_state_when_nothing_fits(client, ana, seeded):
    client.put("/v1/profile", headers=ana, json={"preferences": {"locations": ["Iqaluit, NU"],
                                                                 "hard_constraints": ["location"],
                                                                 "work_modes": ["onsite"]}})
    body = client.get("/v1/jobs/feed?work_mode=onsite", headers=ana).json()
    assert body["items"] == [] and body["checked_count"] > 0  # "No strong matches today. We checked N jobs."


def test_degree_strictness_is_saved_and_kept_when_not_sent(client, ana):
    assert client.get("/v1/profile", headers=ana).json()["preferences"]["degree_strictness"] == "strict"
    client.put("/v1/profile", headers=ana, json={"preferences": {"degree_strictness": "aim_high"}})
    client.put("/v1/profile", headers=ana, json={"preferences": {"locations": ["Ottawa, ON"]}})
    assert client.get("/v1/profile", headers=ana).json()["preferences"]["degree_strictness"] == "aim_high"
    bad = client.put("/v1/profile", headers=ana, json={"preferences": {"degree_strictness": "maybe"}})
    assert bad.status_code == 422


def test_relocation_is_saved_read_and_kept_when_not_sent(client, ana):
    prefs = client.get("/v1/profile", headers=ana).json()["preferences"]
    assert prefs["open_to_relocate"] is False and prefs["relocate_to"] == []
    r = client.put("/v1/profile", headers=ana,
                   json={"preferences": {**prefs, "open_to_relocate": True, "relocate_to": ["Toronto, ON", "AB"]}})
    assert r.status_code == 200, r.text
    assert r.json()["preferences"]["relocate_to"] == ["Toronto, ON", "AB"]
    client.put("/v1/profile", headers=ana, json={"preferences": {"locations": ["Ottawa, ON"]}})  # an older client
    prefs = client.get("/v1/profile", headers=ana).json()["preferences"]
    assert prefs["open_to_relocate"] is True and prefs["relocate_to"] == ["Toronto, ON", "AB"]
    bad = client.put("/v1/profile", headers=ana, json={"preferences": {"relocate_to": [""]}})
    assert bad.status_code == 422


def test_relocation_changes_the_location_gate_of_a_saved_match(client, ana, seeded, dev_mode):
    """Ana's Ottawa is a hard constraint: the Toronto BI job is blocked, then passes once she would move there,
    and passes lower with "anywhere in Canada"."""
    url = f"/v1/jobs/{pid(seeded, 'fx-006')}"

    def location_gate():
        return next(g for g in client.get(url, headers=ana).json()["match"]["gates"] if g["name"] == "location")

    assert location_gate()["status"] == "FAIL"
    prefs = client.get("/v1/profile", headers=ana).json()["preferences"]
    client.put("/v1/profile", headers=ana,
               json={"preferences": {**prefs, "open_to_relocate": True, "relocate_to": ["Toronto, ON"]}})
    assert location_gate() == {"name": "location", "status": "PASS", "reason": "In Toronto, where you'd move.",
                               "posting_quote": "Toronto, ON (Hybrid)"}
    client.put("/v1/profile", headers=ana, json={"preferences": {**prefs, "open_to_relocate": True, "relocate_to": []}})
    gate = location_gate()
    assert gate["status"] == "PASS" and gate["reason"] == "Outside your cities; you're open to moving."
    reasons = client.get(url, headers=ana).json()["match"]["reasons"]
    assert any(r["kind"] == "lower" and r["text"] == gate["reason"] for r in reasons)
    off = {**prefs, "open_to_relocate": False, "relocate_to": []}
    client.put("/v1/profile", headers=ana, json={"preferences": off})
    assert location_gate()["status"] == "FAIL"


def test_job_detail_has_gates_reasons_and_scorers(client, ana, seeded, dev_mode):
    r = client.get(f"/v1/jobs/{pid(seeded, 'fx-005')}", headers=ana).json()
    m = r["match"]
    assert len(m["gates"]) == 9 and len(m["reasons"]) == 3 and len(m["scorers"]) >= 8
    assert r["posting"]["requirements"]["must_skills"] == ["sql", "power bi", "excel"]


def test_analyze_creates_private_scored_posting(client, ana):
    text = ("Junior Data Analyst - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
            "- Experience with Power BI\n\nSalary: $60,000 - $70,000 per year.")
    r = client.post("/v1/analyze", headers=ana, json={"text": text, "company": "Private Co"})
    assert r.status_code == 201, r.text
    assert r.json()["posting"]["scope"] == "private" and r.json()["match"]["fit_label"] == "strong"
    assert client.post("/v1/analyze", headers=ana, json={"text": "too short"}).status_code == 422


PASTED_TWICE = ("Junior Data Analyst - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
                "- Experience with Power BI\n\nSalary: $60,000 - $70,000 per year.")


def test_same_text_analyzed_twice_in_a_row_gives_two_201s(client, ana):
    """Used to return 500: the source_id had the time in seconds, so a repeat in the same second collided."""
    first = client.post("/v1/analyze", headers=ana, json={"text": PASTED_TWICE})
    second = client.post("/v1/analyze", headers=ana, json={"text": PASTED_TWICE})
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["posting"]["id"] != second.json()["posting"]["id"]


def test_same_text_analyzed_many_times_keeps_each_row(client, ana):
    ids = set()
    for _ in range(5):
        r = client.post("/v1/analyze", headers=ana, json={"text": PASTED_TWICE})
        assert r.status_code == 201, r.text
        ids.add(r.json()["posting"]["id"])
    assert len(ids) == 5


def test_upload_validation(client, ana):
    up = lambda name, data, mime: client.post("/v1/profile/cv", headers=ana, files={"file": (name, data, mime)})  # noqa: E731
    assert up("cv.pdf", b"", "application/pdf").json()["code"] == "empty_file"
    assert up("cv.txt", b"hello", "text/plain").status_code == 415
    assert up("cv.pdf", b"PK fake zip", "application/pdf").status_code == 415  # content != extension
    # The CV limit is 20 MB (MAX_CV_UPLOAD_BYTES): 15 MB passes the size check (and fails later, on the content),
    # just over 20 MB is refused.
    mid = b"%PDF-1.4\n" + b"0" * (15 * 1024 * 1024)
    assert up("cv.pdf", mid, "application/pdf").json().get("code") != "file_too_large"
    big = b"%PDF-1.4\n" + b"0" * (20 * 1024 * 1024 + 10)
    r = up("cv.pdf", big, "application/pdf")
    assert r.status_code == 413 and r.json()["code"] == "file_too_large" and "20 MiB" in r.json()["message"]


def test_upload_pdf_and_docx_extract_unconfirmed_redacted_facts(client, ana, seeded):
    from backend.app.config import REPO_ROOT

    cv = (REPO_ROOT / "data" / "fixtures" / "cv_ben.txt").read_text()
    r = client.post("/v1/profile/cv", headers=ana, files={"file": ("cv.pdf", render_pdf(cv), "application/pdf")})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["redactions"]["email"] == 1 and body["redactions"]["phone"] == 1
    assert body["facts"] and all(f["confirmed"] is False for f in body["facts"])
    assert any(f["value"] == "solidworks" for f in body["facts"])
    assert not any("ben.demo@example.com" in (f["evidence_quote"] or "") for f in body["facts"])
    docx = render_docx(cv)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    r2 = client.post("/v1/profile/cv", headers=ana, files={"file": ("cv.docx", docx, mime)})
    assert r2.status_code == 201 and r2.json()["facts"] == []  # same facts are not duplicated


def test_expired_fact_is_excluded_from_matching(client, ana, seeded):
    from backend.app.services.jobs import profile_view

    user = seeded.scalar(select(User).where(User.email == "ana.demo@example.com"))
    expired = seeded.scalar(select(Fact).where(Fact.user_id == user.id, Fact.kind == "licence"))
    assert expired.valid_until is not None
    values = {f.value for f in profile_view(seeded, user).facts}
    assert expired.value not in values and "sql" in values
    profile = client.get("/v1/profile", headers=ana).json()
    assert any(f["value"] == expired.value for f in profile["facts"])  # still visible, just not used


def test_confirming_a_fact_changes_the_profile(client, ana):
    facts = client.get("/v1/profile", headers=ana).json()["facts"]
    sql = next(f for f in facts if f["value"] == "sql")
    r = client.patch(f"/v1/profile/facts/{sql['id']}", headers=ana, json={"level": 2})
    assert r.status_code == 200 and r.json()["level"] == 2
    assert client.delete(f"/v1/profile/facts/{sql['id']}", headers=ana).status_code == 204
