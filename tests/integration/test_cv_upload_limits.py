"""CV upload limits (PR 2): a bad file gets a clear error, and no CV text is cut off without saying so."""

import io

from pypdf import PdfWriter

from backend.app import auth  # noqa: F401  (imports the app modules like test_api_core.py does)


def _blank_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _upload_pdf(client, headers, data: bytes):
    return client.post("/v1/profile/cv", headers=headers, files={"file": ("cv.pdf", data, "application/pdf")})


def test_corrupt_pdf_with_pdf_header_gets_a_clear_422(client, ana):
    r = _upload_pdf(client, ana, b"%PDF-1.4 this is not really a pdf")
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "unreadable_file"


def test_blank_pdf_with_no_text_gets_a_clear_422(client, ana):
    r = _upload_pdf(client, ana, _blank_pdf(1))
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "no_text"


def test_pdf_over_the_page_limit_is_refused_not_truncated(client, ana):
    r = _upload_pdf(client, ana, _blank_pdf(21))
    assert r.status_code == 413, r.text
    assert r.json()["code"] == "too_many_pages"


def test_cv_text_longer_than_the_model_reads_is_refused_not_cut(client, ana, monkeypatch):
    """The model reads at most MAX_CV_CHARS. A longer CV must say so, never be silently truncated."""
    from ai import extract

    monkeypatch.setattr(extract, "MAX_CV_CHARS", 200)
    long_text = "\n".join(f"Project {i}: built a data pipeline with SQL and Python." for i in range(20))
    from backend.app.services.demo_data import render_pdf

    r = _upload_pdf(client, ana, render_pdf(long_text))
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "cv_too_long"
    assert "200" in r.json()["message"]
