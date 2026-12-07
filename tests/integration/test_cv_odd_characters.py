"""Odd characters from real-world PDFs (found by running public CV datasets through the parser) must not
break the upload or the redact preview.

A public CV PDF gave pypdf half of an emoji (a lone UTF-16 surrogate): the preview and the upload both
answered 500, because the text cannot be encoded as UTF-8. 13% of another set had NUL characters, which
PostgreSQL refuses, and most had icon-font glyphs (private use area) in front of contact details.
The PDF here is synthetic and built by hand: its font maps three codes to exactly those characters.
"""

from backend.app import auth  # noqa: F401  (imports the app modules like test_api_core.py does)
from backend.app.services.profile import clean_text, extract_text

SURROGATE, NUL, ICON = "\x01", "\x02", "\x03"  # codes in the PDF; the font's ToUnicode map turns them odd
LINES = ["Jordan Blake", "Data Analyst | Toronto, ON",
         f"{ICON} jordan.blake@example.com {ICON} (416) 555-0113",
         "EXPERIENCE", f"Data Analyst, Example Corp (fictional), Toronto - 2019 to present {SURROGATE}",
         f"- Built SQL{NUL} reports in Python and Power BI.", "SKILLS", "SQL, Python, Power BI"]


def _pdf(lines: list[str]) -> bytes:
    """One page of Helvetica text whose ToUnicode CMap maps printable ASCII to itself and the three special
    codes to U+D83D (lone surrogate), U+0000 (NUL) and U+E000 (private use icon)."""
    pairs = [(f"{c:02X}", f"{c:04X}") for c in range(0x20, 0x7F)] + [("01", "D83D"), ("02", "0000"), ("03", "E000")]
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Odd def "
            "1 begincodespacerange <00> <FF> endcodespacerange "
            f"{len(pairs)} beginbfchar " + " ".join(f"<{a}> <{b}>" for a, b in pairs)
            + " endbfchar endcmap CMapName currentdict /CMap defineresource pop end end")
    content = "BT /F1 11 Tf 72 740 Td 14 TL " + " ".join(f"<{s.encode('latin-1').hex()}> Tj T*" for s in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> "
            "/Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            f"<< /Length {len(cmap)} >>\nstream\n{cmap}\nendstream"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def _odd(text: str) -> list[str]:
    return [hex(ord(c)) for c in text if 0xD800 <= ord(c) <= 0xDFFF or c == "\x00" or 0xE000 <= ord(c) <= 0xF8FF]


def test_the_synthetic_pdf_really_carries_the_odd_characters():
    from io import BytesIO

    from pypdf import PdfReader

    raw = PdfReader(BytesIO(_pdf(LINES))).pages[0].extract_text()
    assert sorted(_odd(raw)) == ["0x0", "0xd83d", "0xe000", "0xe000"]


def test_extract_text_removes_them_and_keeps_the_words():
    text, pages = extract_text(_pdf(LINES), ".pdf")
    assert pages == 1 and _odd(text) == []
    text.encode("utf-8")  # would raise on a lone surrogate
    for kept in ["Jordan Blake", "jordan.blake@example.com", "Built SQL  reports", "SQL, Python, Power BI"]:
        assert kept in text, kept


def test_clean_text_rules():
    assert clean_text("Proﬁle") == "Profile"                       # ligature
    assert clean_text("Jordan") == " Jordan"                       # icon glyph becomes a space
    assert clean_text("a\x00b\x07c\ud83d") == "a b c"                    # NUL, bell -> space; surrogate dropped
    assert clean_text("2019\x002020") == "2019 2020"                    # never glue two years into one number
    assert clean_text("one\r\ntwo\fthree\tfour") == "one\ntwo\nthree\tfour"
    assert clean_text("Zoë Ñúñez 😀") == "Zoë Ñúñez 😀"                  # real letters and whole emoji stay


def test_redact_preview_answers_200_not_500(client, ana):
    r = client.post("/v1/cv/redact-preview", headers=ana, files={"file": ("cv.pdf", _pdf(LINES), "application/pdf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Blake" not in body["text"] and "555-0113" not in body["text"]
    assert body["counts"]["email"] == 1 and body["counts"]["phone"] == 1


def test_upload_answers_201_not_500(client, ana):
    r = client.post("/v1/profile/cv", headers=ana, files={"file": ("cv.pdf", _pdf(LINES), "application/pdf")})
    assert r.status_code == 201, r.text
    assert r.json()["document"]["text_chars"] > 0
