"""PDF and DOCX -> raw text, shared by the CV upload (services/profile.py) and Check a job's file intake
(services/intake.py).

Each caller keeps its own limits, wording and clean-up: the CV upload says "The CV has N pages" and estimates DOCX
pages, Check a job says "That PDF has N pages" and also reads DOCX tables. Only the reading lives here.
"""

from __future__ import annotations

import io

from backend.app.config import get_settings
from backend.app.errors import AppError


def read_pdf(data: bytes, subject: str, unreadable: str) -> tuple[str, int]:
    """(text, pages) of a PDF, its pages joined by newlines, not cleaned.

    Raises AppError 413 `too_many_pages` ("<subject> has N pages; the limit is M.") over MAX_UPLOAD_PAGES and
    422 `unreadable_file` with the `unreadable` message when pypdf can't parse it."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    limit = get_settings().MAX_UPLOAD_PAGES
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
        if pages > limit:
            raise AppError(413, "too_many_pages", f"{subject} has {pages} pages; the limit is {limit}.")
        return "\n".join((page.extract_text() or "") for page in reader.pages), pages
    except PdfReadError as e:
        raise AppError(422, "unreadable_file", unreadable) from e


def read_docx_lines(data: bytes, unreadable: str, tables: bool = False) -> list[str]:
    """A DOCX's paragraphs, one line each; with `tables`, then each table row as "cell | cell" (empty cells
    dropped). Raises AppError 422 `unreadable_file` with the `unreadable` message for a corrupt file."""
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001 - python-docx raises several types for corrupt files
        raise AppError(422, "unreadable_file", unreadable) from e
    lines = [p.text for p in doc.paragraphs]
    if tables:
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
    return lines
