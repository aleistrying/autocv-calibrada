"""POST /v1/cv/redact-preview: shows the text the AI would see. Stores nothing, calls no model, logs no content.

The CV is synthetic; its name, email, phone and street are invented.
"""

import io
import logging
import struct
import zlib

from backend.app.services.demo_data import render_docx, render_pdf

CV = ("Jordan Blake\nData Analyst | Toronto, ON\njordan.blake@example.com | +44 20 7946 0958 | github.com/jblake-demo\n"
      "45 Sample Avenue, Toronto, ON M5V 2T6\nDate of Birth: 12/03/1990\n\nEXPERIENCE\n"
      "Data Analyst, Jordan River Foundation (fictional), Toronto - 2019 to present\n"
      "- Wrote zzpreviewmarker SQL every day.\n\nSKILLS\nSQL, Python, Power BI\n")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SECRETS = ["Blake", "jordan.blake@example.com", "7946", "jblake-demo", "45 Sample Avenue", "M5V", "1990"]


def _png() -> bytes:
    """A 1x1 red PNG, built by hand so the test needs no image library."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
            + chunk(b"IEND", b""))


def _docx_with_photo(text: str) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_picture(io.BytesIO(_png()))  # a "headshot" above the name, like many CV templates
    for line in text.splitlines():
        doc.add_paragraph(line)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _preview(client, headers, name, data, mime):
    return client.post("/v1/cv/redact-preview", headers=headers, files={"file": (name, data, mime)})


def test_preview_needs_a_login(client):
    r = _preview(client, {}, "cv.pdf", render_pdf(CV), "application/pdf")
    assert r.status_code == 401


def test_preview_pdf_returns_redacted_text_and_counts(client, ana):
    r = _preview(client, ana, "cv.pdf", render_pdf(CV), "application/pdf")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"text", "counts", "segments"}
    for secret in SECRETS:
        assert secret not in body["text"], secret
    for kept in ["Data Analyst | Toronto, ON", "Jordan River Foundation", "2019 to present", "SQL, Python, Power BI"]:
        assert kept in body["text"], kept
    c = body["counts"]
    assert c["name"] == 1 and c["email"] == 1 and c["phone"] == 1 and c["url"] == 1 and c["dob"] == 1
    assert c["address"] == 1 and c["postal_code"] == 1


def test_preview_docx_drops_the_photo(client, ana):
    r = _preview(client, ana, "cv.docx", _docx_with_photo(CV), DOCX)
    assert r.status_code == 200, r.text
    text = r.json()["text"]
    assert "PNG" not in text and "IHDR" not in text and "image" not in text.lower()
    assert text.lstrip().startswith("[NAME]\nData Analyst | Toronto, ON")  # the photo paragraph is left empty


def test_preview_stores_nothing_and_calls_no_model(client, ana, monkeypatch):
    from ai import llm
    from backend.app.db import SessionLocal
    from backend.app.models import CVDocument, Fact

    def boom(*args, **kwargs):
        raise AssertionError("the preview must not call a model")

    monkeypatch.setattr(llm, "complete_json", boom)
    monkeypatch.setattr(llm, "get_provider", boom)
    with SessionLocal() as s:
        before = (s.query(CVDocument).count(), s.query(Fact).count())
    r = _preview(client, ana, "cv.docx", render_docx(CV), DOCX)
    assert r.status_code == 200, r.text
    with SessionLocal() as s:
        assert (s.query(CVDocument).count(), s.query(Fact).count()) == before


def test_preview_logs_nothing_about_the_content(client, ana, caplog):
    with caplog.at_level(logging.DEBUG):
        r = _preview(client, ana, "cv.pdf", render_pdf(CV), "application/pdf")
    assert r.status_code == 200
    for needle in SECRETS + ["zzpreviewmarker", "Jordan River", "[NAME]", "Power BI"]:
        assert needle not in caplog.text, needle


def test_preview_uses_the_upload_checks(client, ana):
    assert _preview(client, ana, "cv.txt", b"hello", "text/plain").status_code == 415
    assert _preview(client, ana, "cv.pdf", b"", "application/pdf").json()["code"] == "empty_file"
    assert _preview(client, ana, "cv.pdf", b"PK fake", "application/pdf").status_code == 415


def test_cv_limit_is_20_mib(client, ana):
    """15 MiB passes the size check (then fails as an unreadable PDF); just over 20 MiB is refused as too large."""
    fifteen = b"%PDF-1.4\n" + b"0" * (15 * 1024 * 1024)
    r = _preview(client, ana, "cv.pdf", fifteen, "application/pdf")
    assert r.json()["code"] != "file_too_large", r.text
    big = b"%PDF-1.4\n" + b"0" * (20 * 1024 * 1024 + 10)
    for path in ["/v1/cv/redact-preview", "/v1/profile/cv"]:
        r = client.post(path, headers=ana, files={"file": ("cv.pdf", big, "application/pdf")})
        assert r.status_code == 413 and r.json()["code"] == "file_too_large", path
        assert "20 MiB" in r.json()["message"]


def test_preview_pdf_drops_the_photo(client, ana):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.image(io.BytesIO(_png()), x=10, y=10, w=20)  # the headshot
    pdf.set_font("Helvetica", size=10)
    pdf.set_y(40)
    for line in CV.splitlines():
        pdf.cell(0, 5, line, new_x="LMARGIN", new_y="NEXT")
    r = _preview(client, ana, "cv.pdf", bytes(pdf.output()), "application/pdf")
    assert r.status_code == 200, r.text
    text = r.json()["text"]
    assert "PNG" not in text and "IHDR" not in text and text.lstrip().startswith("[NAME]")


def test_get_is_a_capability_flag_that_never_fails_for_a_signed_in_user(client, ana):
    """The Profile page's availability probe: a GET that answers 200, so loading Profile logs no failed request
    (the old probe, an empty POST, got a 422 on every load)."""
    r = client.get("/v1/cv/redact-preview", headers=ana)
    assert r.status_code == 200 and r.json() == {"available": True}
    assert client.get("/v1/cv/redact-preview").status_code == 401


def test_preview_segments_line_up_with_the_real_redaction(client, ana):
    """segments = the original text in pieces, each removed piece tagged with its kind: joined they give the parsed
    CV back, and with every removed piece swapped for its tag they give exactly `text`, the redacted text."""
    r = _preview(client, ana, "cv.docx", render_docx(CV), DOCX)
    body = r.json()
    segs = body["segments"]
    assert segs, "segments missing"
    rebuilt = "".join(f"[{s['tag'].upper()}]" if s["tag"] else s["text"] for s in segs)
    assert rebuilt == body["text"]
    removed = {s["tag"]: s["text"] for s in segs if s["tag"]}
    assert removed["email"] == "jordan.blake@example.com"
    assert removed["phone"] == "+44 20 7946 0958"
    assert removed["url"] == "github.com/jblake-demo"
    assert "Blake" in removed["name"]
    assert sum(1 for s in segs if s["tag"]) == sum(body["counts"].values())


def test_auth_config_names_the_model_in_use(client):
    """The app's "AI: ..." line. Tests run the fake: nothing leaves the server."""
    ai = client.get("/v1/auth/config").json()["ai"]
    assert ai == {"provider": "fake", "model": "fake-rules-v1", "label": "offline demo", "sends_out": False}
