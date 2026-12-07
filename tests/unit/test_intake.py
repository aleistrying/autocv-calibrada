"""Check-a-job intake (backend/app/services/intake.py): every input type, the SSRF guard, redirects, the
size cap and HTML stripping. A fake fetcher stands in for the network: nothing here opens a socket."""

from __future__ import annotations

import pytest

from backend.app.errors import AppError
from backend.app.services import intake as I
from backend.app.services.demo_data import render_docx, render_pdf

POSTING = ("Junior Data Analyst\nCompany: Northwind Example Co (fictional)\nOttawa, ON (hybrid)\n"
           "Requirements: SQL, Power BI and Excel. Bachelor degree. Salary $60,000 - $70,000 a year.")

PAGE = """<!doctype html><html><head><title>Junior Data Analyst - Northwind Careers</title>
<meta property="og:site_name" content="Northwind Example Co">
<style>.x{color:red}</style><script>var secret = "do not read";</script></head>
<body><nav>Home | Jobs | Sign in</nav><h1>Junior Data Analyst</h1>
<p>Ottawa, ON &amp; hybrid. We want SQL, Power BI and Excel.</p>
<ul><li>Bachelor degree</li><li>2 years of experience</li></ul>
<footer>Cookie policy</footer></body></html>"""


class FakeFetcher:
    """Maps host -> addresses and URL -> FetchResult. Records every URL fetched."""

    def __init__(self, pages: dict[str, I.FetchResult], dns: dict[str, list[str]] | None = None):
        self.pages, self.dns, self.calls = pages, dns or {}, []

    def resolve(self, host: str) -> list[str]:
        return self.dns.get(host, ["93.184.215.14"])  # a public address by default

    def get(self, url: str, max_bytes: int, timeout: float) -> I.FetchResult:
        self.calls.append(url)
        return self.pages.get(url, I.FetchResult(404, {}, b""))


def html(body: str, status: int = 200) -> I.FetchResult:
    return I.FetchResult(status, {"content-type": "text/html; charset=utf-8"}, body.encode())


# ------------------------------------------------------------------ pasted text and Markdown
def test_plain_text_guesses_title_and_company():
    got = I.intake(POSTING, None, None, None, FakeFetcher({}))
    # No "Title:" line: the first line is the title.
    assert got.kind == "text" and got.title == "Junior Data Analyst"
    assert got.company == "Northwind Example Co (fictional)"
    at = I.intake("Data Analyst at Example Health (fictional)\n" + POSTING, None, None, None, FakeFetcher({}))
    assert at.title == "Data Analyst"


def test_a_sentence_first_line_gives_a_short_title():
    one_line = ("Junior Data Analyst in Toronto, hybrid. Requirements: Python, SQL and a bachelor degree. "
                "Pay 60,000 CAD per year.")
    assert I.intake(one_line, None, None, None, FakeFetcher({})).title == "Junior Data Analyst"
    long_role = ("Senior Business Intelligence and Data Visualization Analyst for Regional Health Operations "
                 "Planning Team")
    assert len(I.guess_title_company(long_role)[0]) <= 80


def test_markdown_is_stripped_and_heading_is_title():
    md = ("# Data Engineer\n\n**Company:** Example Rail (fictional)\n\n## Must have\n- [Python](https://x.test)\n"
          "- *Airflow* and `SQL`\n\n---\nToronto, ON. Salary $90,000 a year. Two years of experience.")
    got = I.intake(md, None, None, None, FakeFetcher({}))
    assert got.kind == "markdown" and got.title == "Data Engineer"
    assert got.company == "Example Rail (fictional)"
    assert "#" not in got.text and "**" not in got.text and "](" not in got.text and "`" not in got.text
    assert "- Python" in got.text


def test_too_little_text_and_nothing_given():
    with pytest.raises(AppError) as e:
        I.intake("short", None, None, None, FakeFetcher({}))
    assert e.value.code == "too_little_text"
    with pytest.raises(AppError) as e:
        I.intake("   ", None, None, None, FakeFetcher({}))
    assert e.value.code == "no_input"
    with pytest.raises(AppError) as e:
        I.intake(POSTING, "https://jobs.example.com/1", None, None, FakeFetcher({}))
    assert e.value.code == "too_many_inputs"


def test_long_text_is_cut_and_flagged():
    got = I.intake("Data Analyst\n" + "SQL and Python. " * 3000, None, None, None, FakeFetcher({}))
    assert got.truncated and len(got.text) == I.MAX_CHARS


# ------------------------------------------------------------------ HTML
def test_html_stripping_drops_scripts_styles_and_chrome():
    got = I.read_html(PAGE)
    assert "do not read" not in got.text and "color:red" not in got.text
    assert "Cookie policy" not in got.text and "Sign in" not in got.text
    assert "Ottawa, ON & hybrid" in got.text and "- Bachelor degree" in got.text
    assert got.title == "Junior Data Analyst" and got.company == "Northwind"


def test_html_prefers_jsonld_jobposting():
    page = """<html><head><script type="application/ld+json">{"@context":"https://schema.org",
    "@type":"JobPosting","title":"Field Data Analyst","hiringOrganization":{"@type":"Organization",
    "name":"Ottawa Example Agency"},"description":"<p>We need SQL and Power BI.</p><p>Class G licence.
    Hybrid in Ottawa, ON. Salary $75,000 a year with benefits and training.</p>"}</script></head>
    <body><p>menu</p></body></html>"""
    got = I.read_html(page)
    assert got.title == "Field Data Analyst" and got.company == "Ottawa Example Agency"
    assert "Class G licence" in got.text and "<p>" not in got.text


# ------------------------------------------------------------------ files
@pytest.mark.parametrize("name,maker,kind", [
    ("job.pdf", lambda t: render_pdf(t), "pdf"),
    ("job.docx", lambda t: render_docx(t), "docx"),
    ("job.txt", lambda t: t.encode(), "txt"),
    ("job.md", lambda t: ("# Junior Data Analyst\n\n" + t).encode(), "md"),
    ("job.html", lambda t: f"<html><body><h1>Junior Data Analyst</h1><p>{t}</p></body></html>".encode(), "html"),
    ("job", lambda t: f"<!DOCTYPE html><html><body><p>{t}</p></body></html>".encode(), "html"),  # sniffed
])
def test_each_file_type_reads(name, maker, kind):
    got = I.intake(None, None, maker(POSTING), name, FakeFetcher({}))
    assert got.kind == kind
    assert "Power BI" in got.text


def test_bad_files_get_plain_errors():
    fetch = FakeFetcher({})
    cases = [
        (b"", "job.pdf", "empty_file"),
        (b"\x89PNG\r\n\x1a\n" + b"0" * 100, "shot.png", "image_not_supported"),
        (b"\xff\xd8\xff\xe0" + b"0" * 100, "photo", "image_not_supported"),
        (b"not a pdf at all", "job.pdf", "unsupported_type"),
        (b"%PDF-1.4 broken", "job.pdf", "unreadable_file"),
        (b"PK\x03\x04broken", "job.docx", "unreadable_file"),
        (b"\x00\x01\x02binary" * 10, "job.bin", "unsupported_type"),
        (b"PK\x03\x04zip", "slides.pptx", "unsupported_type"),
    ]
    for data, name, code in cases:
        with pytest.raises(AppError) as e:
            I.intake(None, None, data, name, fetch)
        assert e.value.code == code, (name, e.value.code)


def test_file_size_cap(monkeypatch):
    from backend.app.config import get_settings

    monkeypatch.setattr(get_settings(), "MAX_UPLOAD_BYTES", 100)
    with pytest.raises(AppError) as e:
        I.intake(None, None, b"x" * 101, "job.txt", FakeFetcher({}))
    assert e.value.code == "file_too_large" and e.value.status == 413


# ------------------------------------------------------------------ URLs and the SSRF guard
def test_url_reads_a_public_page_and_pasted_link_counts_as_url():
    fetch = FakeFetcher({"https://jobs.example.com/1": html(PAGE)})
    got = I.intake("https://jobs.example.com/1", None, None, None, fetch)  # pasted into the text box
    assert got.kind == "url" and got.url == "https://jobs.example.com/1" and got.title == "Junior Data Analyst"


@pytest.mark.parametrize("url,dns", [
    ("http://127.0.0.1/admin", {}),
    ("http://localhost/", {"localhost": ["127.0.0.1"]}),
    ("http://10.0.0.5/", {}),
    ("http://192.168.1.1/", {}),
    ("http://169.254.169.254/latest/meta-data/", {}),  # cloud metadata, link-local
    ("http://[::1]/", {}),
    ("http://[::ffff:127.0.0.1]/", {}),
    ("http://intranet.example.com/", {"intranet.example.com": ["10.1.2.3"]}),
    ("http://mixed.example.com/", {"mixed.example.com": ["93.184.215.14", "172.16.0.1"]}),
])
def test_ssrf_refuses_private_addresses(url, dns):
    fetch = FakeFetcher({}, dns)
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.code == "url_not_allowed"
    assert fetch.calls == []  # refused before any request


@pytest.mark.parametrize("url,code", [
    ("ftp://example.com/job", "bad_url"),
    ("file:///etc/passwd", "bad_url"),
    ("https://user:pw@example.com/job", "url_not_allowed"),
    ("https://example.com:8080/job", "url_not_allowed"),
    ("https://www.linkedin.com/jobs/view/123", "url_unreadable"),
    ("https://lnkd.in/abc", "url_unreadable"),
])
def test_url_rules(url, code):
    fetch = FakeFetcher({})
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.code == code and fetch.calls == []


def test_redirects_are_followed_and_each_hop_rechecked():
    ok = FakeFetcher({
        "https://short.example.com/j": I.FetchResult(302, {"location": "/real"}, b""),
        "https://short.example.com/real": html(PAGE),
    })
    assert I.fetch_url("https://short.example.com/j", ok).url == "https://short.example.com/real"
    hop = "https://short.example.com/j"
    evil = FakeFetcher({hop: I.FetchResult(301, {"location": "http://169.254.169.254/"}, b"")})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://short.example.com/j", evil)
    assert e.value.code == "url_not_allowed" and evil.calls == ["https://short.example.com/j"]
    to_linkedin = FakeFetcher({hop: I.FetchResult(302, {"location": "https://linkedin.com/x"}, b"")})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://short.example.com/j", to_linkedin)
    assert e.value.code == "url_unreadable"


def test_redirect_loop_stops():
    loop = FakeFetcher({f"https://r.example.com/{i}": I.FetchResult(302, {"location": f"/{i + 1}"}, b"")
                        for i in range(10)})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://r.example.com/0", loop)
    assert e.value.code == "url_unreadable" and len(loop.calls) == I.MAX_REDIRECTS + 1


def test_page_size_cap_and_unreadable_pages():
    huge = b"a" * (I.MAX_PAGE_BYTES + 1)
    big = FakeFetcher({"https://e.example.com/": I.FetchResult(200, {"content-type": "text/html"}, huge)})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://e.example.com/", big)
    assert e.value.code == "page_too_large"
    cases = {
        "https://e.example.com/login": html("<html><body><h1>Sign in to see this job</h1><form>Email</form>"
                                            "</body></html>"),
        "https://e.example.com/empty": html("<html><body><script>app()</script></body></html>"),
        "https://e.example.com/403": html("Forbidden", 403),
        "https://e.example.com/png": I.FetchResult(200, {"content-type": "image/png"}, b"\x89PNG"),
    }
    for url in [*cases, "https://e.example.com/missing"]:
        with pytest.raises(AppError) as e:
            I.fetch_url(url, FakeFetcher(cases))
        assert e.value.code == "url_unreadable", url


def test_network_error_is_friendly():
    class Boom(FakeFetcher):
        def get(self, url, max_bytes, timeout):
            raise TimeoutError("slow")

    with pytest.raises(AppError) as e:
        I.fetch_url("https://slow.example.com/", Boom({}))
    assert e.value.code == "url_unreadable" and "paste the text" in e.value.message.lower()


def test_unresolvable_host():
    class NoDns(FakeFetcher):
        def resolve(self, host):
            return []

    with pytest.raises(AppError) as e:
        I.fetch_url("https://nowhere.example.com/", NoDns({}))
    assert e.value.code == "url_unreadable"
