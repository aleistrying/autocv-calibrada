"""backend/app/services/documents.py: the one PDF/DOCX reader behind the CV upload and Check a job's file intake."""

import io

import pytest
from docx import Document
from pypdf import PdfWriter

from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.services import documents, intake, profile


def _blank_pdf(pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _docx_with_table() -> bytes:
    doc = Document()
    doc.add_paragraph("Data Analyst")
    table = doc.add_table(rows=1, cols=3)
    table.rows[0].cells[0].text = "Toronto"
    table.rows[0].cells[2].text = "$80,000"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture
def two_page_limit(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_PAGES", "2")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_each_caller_keeps_its_own_page_limit_message(two_page_limit):
    pdf = _blank_pdf(3)
    with pytest.raises(AppError) as cv:
        profile.extract_text(pdf, ".pdf")
    with pytest.raises(AppError) as job:
        intake.read_file(pdf, "job.pdf")
    assert cv.value.code == job.value.code == "too_many_pages"
    assert cv.value.message == "The CV has 3 pages; the limit is 2."
    assert job.value.message == "That PDF has 3 pages; the limit is 2."


def test_unreadable_files_keep_their_messages():
    with pytest.raises(AppError) as pdf:
        documents.read_pdf(b"%PDF-1.4 broken", "That PDF", "nope")
    assert (pdf.value.code, pdf.value.message) == ("unreadable_file", "nope")
    with pytest.raises(AppError) as docx:
        profile.extract_text(b"PK\x03\x04 not a docx", ".docx")
    assert docx.value.message == "We couldn't read that DOCX file."


def test_docx_tables_only_when_asked():
    data = _docx_with_table()
    assert documents.read_docx_lines(data, "x") == ["Data Analyst"]
    assert documents.read_docx_lines(data, "x", tables=True) == ["Data Analyst", "Toronto | $80,000"]
