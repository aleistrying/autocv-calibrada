"""POST /v1/analyze/source and PATCH /v1/analyze/{id}: every input reaches the private analyze path,
results stay private to their owner, and the old JSON endpoint still works. The link fetcher is a fake
injected through FastAPI's dependency_overrides, so no test touches the network."""

from __future__ import annotations

import pytest

from backend.app.main import app
from backend.app.services.demo_data import render_docx, render_pdf
from backend.app.services.intake import FetchResult, get_fetcher

TEXT = ("Junior Data Analyst\nCompany: Northwind Example Co (fictional)\nOttawa, ON (hybrid)\n"
        "Requirements: SQL, Power BI and Excel. Salary $60,000 - $70,000 a year.")
PAGE = ("<html><head><title>Junior Data Analyst - Northwind Careers</title></head><body>"
        f"<h1>Junior Data Analyst</h1><p>{TEXT}</p></body></html>")


class FakeFetcher:
    """jobs.ashbyhq.com stands in for a board whose DNS was pointed at a private address."""

    def resolve(self, host):
        return {"jobs.ashbyhq.com": ["10.0.0.7"]}.get(host, ["93.184.215.14"])

    def get(self, url, ip, max_bytes, timeout):
        if url in ("https://jobs.lever.co/northwind/42", "https://jobs.lever.co/northwind/43"):
            page = PAGE.replace("</body>", f"<p>Ref {url[-2:]}</p></body>")  # distinct text per page
            return FetchResult(200, {"content-type": "text/html"}, page.encode())
        return FetchResult(404, {}, b"")


@pytest.fixture
def fake_fetch():
    app.dependency_overrides[get_fetcher] = lambda: FakeFetcher()
    yield
    app.dependency_overrides.pop(get_fetcher, None)


def post(client, headers, **kw):
    files = {"file": kw.pop("file")} if "file" in kw else None
    return client.post("/v1/analyze/source", headers=headers, data=kw, files=files)


def test_text_markdown_and_files_are_scored_privately(client, ana, ben, fake_fetch):
    inputs = [
        dict(text=TEXT),
        dict(text="# Junior Data Analyst\n\n**Company:** Northwind (fictional)\n\n" + TEXT),
        dict(file=("job.pdf", render_pdf(TEXT), "application/pdf")),
        dict(file=("job.docx", render_docx(TEXT), "application/octet-stream")),
        dict(file=("job.txt", TEXT.encode(), "text/plain")),
        dict(file=("job.md", ("# Junior Data Analyst\n\n" + TEXT).encode(), "text/markdown")),
        dict(file=("job.html", PAGE.encode(), "text/html")),
    ]
    kinds = []
    # Each input gets its own text: the same text twice within one second collides on source_id until
    # Carlos's fix for issue #48 lands (backend/app/services/jobs.py, not touched here).
    for i, kw in enumerate(inputs):
        if "text" in kw:
            kw["text"] += f" Ref {i}."
        else:
            name, data, mime = kw["file"]
            kw["file"] = (name, data.replace(b"a year.", f"a year. Ref {i}.".encode()) if i > 3 else
                          (render_pdf if name.endswith(".pdf") else render_docx)(TEXT + f" Ref {i}."),
                          mime)
        r = post(client, ana, **kw)
        assert r.status_code == 201, r.text
        body = r.json()
        kinds.append(body["source_kind"])
        assert body["posting"]["scope"] == "private" and body["chars"] >= 50
        assert body["match"]["fit_label"] in {"strong", "possible", "weak"}
        # Private to Ana: Ben gets a 404 for the same id.
        assert client.get(f"/v1/jobs/{body['posting']['id']}", headers=ben).status_code == 404
        assert client.get(f"/v1/jobs/{body['posting']['id']}", headers=ana).status_code == 200
    assert kinds == ["text", "markdown", "pdf", "docx", "txt", "md", "html"]


def test_company_is_read_from_the_text(client, ana, fake_fetch):
    body = post(client, ana, text=TEXT).json()
    assert body["posting"]["title"] == "Junior Data Analyst"
    assert body["posting"]["company"] == "Northwind Example Co (fictional)"


def test_url_with_fake_fetcher(client, ana, fake_fetch):
    r = post(client, ana, url="https://jobs.lever.co/northwind/42")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source_kind"] == "url" and body["posting"]["url"] == "https://jobs.lever.co/northwind/42"
    assert body["posting"]["title"] == "Junior Data Analyst"
    assert body["posting"]["company"] == "Northwind Example Co (fictional)"  # the labelled line beats <title>
    pasted = post(client, ana, text="https://jobs.lever.co/northwind/43")  # a link pasted in the text box
    assert pasted.status_code == 201 and pasted.json()["source_kind"] == "url"


@pytest.mark.parametrize("kw,status,code", [
    (dict(url="https://jobs.ashbyhq.com/northwind/1"), 400, "url_not_allowed"),  # resolves to 10.0.0.7
    (dict(url="https://127.0.0.1:8000/v1/me"), 400, "url_not_allowed"),
    (dict(url="https://127.0.0.1/v1/me"), 422, "url_not_supported"),
    (dict(url="http://jobs.lever.co/northwind/42"), 400, "bad_url"),
    (dict(url="https://jobs.example.com/42"), 422, "url_not_supported"),
    (dict(text="https://careers.example.com/42"), 422, "url_not_supported"),  # a link pasted in the text box
    (dict(url="https://www.linkedin.com/jobs/view/1"), 422, "url_not_supported"),
    (dict(url="https://jobs.lever.co/northwind/missing"), 422, "url_unreadable"),
    (dict(text="too short"), 422, "too_little_text"),
    (dict(), 400, "no_input"),
    (dict(file=("pic.png", b"\x89PNG\r\n\x1a\n0000", "image/png")), 415, "image_not_supported"),
    (dict(file=("job.pdf", b"", "application/pdf")), 400, "empty_file"),
])
def test_errors_are_plain(client, ana, fake_fetch, kw, status, code):
    r = post(client, ana, **kw)
    assert r.status_code == status and r.json()["code"] == code, r.text
    assert r.json()["message"] and r.json()["trace_id"]


def test_pasted_html_is_scored_as_html(client, ana, fake_fetch):
    """The way forward for a site we don't fetch: paste the page's HTML (or drop the saved .html file)."""
    r = post(client, ana, text=PAGE.replace("</body>", "<script>steal()</script><p>Ref html</p></body>"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source_kind"] == "html" and body["posting"]["title"] == "Junior Data Analyst"
    assert body["posting"]["scope"] == "private" and body["posting"]["url"] is None


def test_needs_sign_in(client):
    assert client.post("/v1/analyze/source", data={"text": TEXT}).status_code == 401


def test_relabel_is_owner_only_and_rescores(client, ana, ben, fake_fetch):
    body = post(client, ana, text="x" * 10 + "\n" + TEXT).json()
    pid = body["posting"]["id"]
    r = client.patch(f"/v1/analyze/{pid}", headers=ana, json={"title": "Junior Data Analyst", "company": "Northwind"})
    assert r.status_code == 200, r.text
    assert r.json()["posting"]["title"] == "Junior Data Analyst" and r.json()["posting"]["company"] == "Northwind"
    assert client.get(f"/v1/jobs/{pid}", headers=ana).json()["posting"]["title"] == "Junior Data Analyst"
    assert client.patch(f"/v1/analyze/{pid}", headers=ben, json={"title": "Mine now"}).status_code == 404
    public_id = client.get("/v1/jobs/feed", headers=ana).json()["items"][0]["posting"]["id"]
    assert client.patch(f"/v1/analyze/{public_id}", headers=ana, json={"title": "Edited"}).status_code == 404
    assert client.patch(f"/v1/analyze/{pid}", headers=ana, json={"title": ""}).status_code == 422


def test_old_json_endpoint_still_works(client, ana):
    r = client.post("/v1/analyze", headers=ana, json={"text": TEXT, "title": "Junior Data Analyst"})
    assert r.status_code == 201 and r.json()["posting"]["scope"] == "private"


# ------------------------------------------------------------------ LLM usage limits (#64)
@pytest.fixture
def limits(monkeypatch):
    """Set LLM_RATE_LIMIT_* for one test; the settings cache and the counters are reset around it."""
    from backend.app import ratelimit
    from backend.app.config import get_settings

    def apply(**values):
        for k, v in values.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
    ratelimit.reset()
    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()
    ratelimit.reset()


def test_source_route_shares_the_llm_limits(client, fake_fetch, limits):
    from tests.conftest import login

    limits(LLM_RATE_LIMIT_PER_HOUR=2)
    ana, ben = login(client, "ana"), login(client, "ben")
    first = post(client, ana, text=TEXT + " Limit 1.")
    assert first.status_code == 201
    # One budget per user across the AI routes: the JSON analyze counts toward the same hour.
    assert client.post("/v1/analyze", headers=ana, json={"text": TEXT + " Limit 2."}).status_code == 201
    r = post(client, ana, text=TEXT + " Limit 3.")
    assert r.status_code == 429 and r.json()["code"] == "rate_limited"
    assert post(client, ana, url="https://jobs.lever.co/northwind/42").status_code == 429  # links too
    assert post(client, ben, text=TEXT + " Limit 4.").status_code == 201  # per user
    # Fixing a title rescores without the LLM, so it stays available after the AI budget is used up.
    pid = first.json()["posting"]["id"]
    assert client.patch(f"/v1/analyze/{pid}", headers=ana, json={"title": "Junior Data Analyst"}).status_code == 200


def test_source_route_counts_toward_the_global_day(client, fake_fetch, limits):
    from tests.conftest import login

    limits(LLM_RATE_LIMIT_GLOBAL_PER_DAY=1)
    ana, ben = login(client, "ana"), login(client, "ben")
    assert post(client, ana, text=TEXT + " Global 1.").status_code == 201
    assert post(client, ben, text=TEXT + " Global 2.").status_code == 429
