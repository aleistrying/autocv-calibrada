"""Check-a-job intake (backend/app/services/intake.py): every input type, the job-board allowlist, the SSRF
guard with its pinned address, redirects, the size cap and HTML stripping. A fake fetcher (and, for the real
HttpFetcher, an httpx MockTransport) stands in for the network: nothing here opens a socket."""

from __future__ import annotations

import json

import httpx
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
    """Maps host -> addresses and URL -> FetchResult. Records every URL fetched and the address it was
    pinned to (`pinned`), so tests can prove the request goes to the address that was checked."""

    def __init__(self, pages: dict[str, I.FetchResult], dns: dict[str, list[str]] | None = None):
        self.pages, self.dns, self.calls, self.pinned = pages, dns or {}, [], []

    def resolve(self, host: str) -> list[str]:
        return self.dns.get(host, ["93.184.215.14"])  # a public address by default

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> I.FetchResult:
        self.calls.append(url)
        self.pinned.append(ip)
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
        I.intake(POSTING, "https://jobs.lever.co/northwind/1", None, None, FakeFetcher({}))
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


# ------------------------------------------------------------------ URLs: the allowlist and the SSRF guard
LEVER = "https://jobs.lever.co/northwind/1f2e3d4c"


def test_url_reads_an_allowlisted_page_and_pasted_link_counts_as_url():
    fetch = FakeFetcher({LEVER: html(PAGE)})
    got = I.intake(LEVER, None, None, None, fetch)  # pasted into the text box
    assert got.kind == "url" and got.url == LEVER and got.title == "Junior Data Analyst"
    assert fetch.pinned == ["93.184.215.14"]  # the request went to the address that was checked


@pytest.mark.parametrize("url", [
    "https://jobs.lever.co/northwind/1",
    "https://jobs.ashbyhq.com/northwind/3136a5a5",
    "https://jobs.smartrecruiters.com/Northwind/744000165777936",
    "https://boards.greenhouse.io/northwind/jobs/123",
    "https://job-boards.greenhouse.io/northwind/jobs/123",
    "https://JOBS.LEVER.CO./northwind/1",  # case and a trailing dot don't matter
])
def test_allowlisted_boards_pass_the_check(url):
    target = I.check_url(url, FakeFetcher({}))
    assert target.ip == "93.184.215.14" and target.host in I.ALLOWED_HOSTS


@pytest.mark.parametrize("url", [
    "https://jobs.example.com/42",  # any other site
    "https://careers.northwind.example/jobs/1",
    "https://lever.co.evil.example/northwind/1",  # an allowlisted name as a prefix of another domain
    "https://evil-jobs.lever.co/northwind/1",  # another subdomain of a board's domain
    "https://northwind.wd3.myworkdayjobs.com/en-US/careers/job/1",  # Workday pages need JavaScript
    "https://www.indeed.com/viewjob?jk=1",
    "https://93.184.215.14/job",  # an address instead of a name
    "https://[2606:2800:220:1::]/job",
])
def test_other_sites_are_not_supported_and_never_fetched(url):
    fetch = FakeFetcher({})
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.status == 422 and e.value.code == "url_not_supported"
    assert "paste" in e.value.message.lower()
    assert fetch.calls == []


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/123", "https://lnkd.in/abc"])
def test_linkedin_is_not_supported_with_its_own_message(url):
    with pytest.raises(AppError) as e:
        I.fetch_url(url, FakeFetcher({}))
    assert e.value.code == "url_not_supported" and "LinkedIn" in e.value.message


@pytest.mark.parametrize("dns", [
    ["127.0.0.1"],
    ["10.1.2.3"],
    ["192.168.1.1"],
    ["172.16.0.1"],
    ["169.254.169.254"],  # cloud metadata, link-local
    ["100.64.0.1"],  # carrier-grade NAT
    ["0.0.0.0"],
    ["::1"],
    ["::ffff:127.0.0.1"],
    ["fd00::1"],  # unique local IPv6
    ["fe80::1%eth0"],
    ["64:ff9b::7f00:1"],  # NAT64 of 127.0.0.1 (QA review 2026-12-07)
    ["64:ff9b::a9fe:a9fe"],  # NAT64 of the cloud metadata address
    ["64:ff9b:1::a00:1"],  # local-use NAT64 prefix
    ["93.184.215.14", "10.0.0.1"],  # one bad address is enough to refuse
])
def test_an_allowlisted_name_that_resolves_to_a_private_address_is_refused(dns):
    """A board's DNS (or a poisoned resolver) pointing at our own network must not reach it."""
    fetch = FakeFetcher({}, {"jobs.lever.co": dns})
    with pytest.raises(AppError) as e:
        I.fetch_url(LEVER, fetch)
    assert e.value.code == "url_not_allowed"
    assert fetch.calls == []  # refused before any request


def test_dns_rebinding_cannot_swap_the_address_after_the_check():
    """The fetcher is handed the address that was checked; a resolver that answers differently on a
    second lookup is never asked again for this hop."""

    class Rebinding(FakeFetcher):
        def __init__(self, pages):
            super().__init__(pages)
            self.lookups = 0

        def resolve(self, host):
            self.lookups += 1
            return ["93.184.215.14"] if self.lookups == 1 else ["127.0.0.1"]

    fetch = Rebinding({LEVER: html(PAGE)})
    I.fetch_url(LEVER, fetch)
    assert fetch.lookups == 1 and fetch.pinned == ["93.184.215.14"]


def test_ipv4_is_preferred_when_a_host_has_both():
    fetch = FakeFetcher({}, {"jobs.lever.co": ["2606:4700::6810:1", "104.16.1.1"]})
    assert I.check_url(LEVER, fetch).ip == "104.16.1.1"


@pytest.mark.parametrize("url,code", [
    ("ftp://jobs.lever.co/job", "bad_url"),
    ("file:///etc/passwd", "bad_url"),
    ("http://jobs.lever.co/northwind/1", "bad_url"),  # https only
    ("https://user:pw@jobs.lever.co/northwind/1", "url_not_allowed"),
    ("https://jobs.lever.co:8443/northwind/1", "url_not_allowed"),
    ("https://jobs.lever.co:99999/x", "bad_url"),
])
def test_url_rules(url, code):
    fetch = FakeFetcher({})
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.code == code and fetch.calls == []


def test_redirects_stay_on_the_allowlist_and_each_hop_is_rechecked():
    ok = FakeFetcher({
        "https://jobs.lever.co/northwind/j": I.FetchResult(302, {"location": "/northwind/real"}, b""),
        "https://jobs.lever.co/northwind/real": html(PAGE),
    })
    assert I.fetch_url("https://jobs.lever.co/northwind/j", ok).url == "https://jobs.lever.co/northwind/real"
    hop = "https://jobs.lever.co/northwind/j"
    for location, code in [("http://169.254.169.254/", "bad_url"),
                           ("https://169.254.169.254/", "url_not_supported"),
                           ("https://careers.northwind.example/job/1", "url_not_supported"),
                           ("https://linkedin.com/x", "url_not_supported")]:
        evil = FakeFetcher({hop: I.FetchResult(301, {"location": location}, b"")})
        with pytest.raises(AppError) as e:
            I.fetch_url(hop, evil)
        assert e.value.code == code and evil.calls == [hop], location


def test_redirect_to_a_rebound_board_address_is_refused():
    fetch = FakeFetcher({"https://jobs.lever.co/northwind/j": I.FetchResult(302, {"location": "https://jobs.ashbyhq.com/x"},
                                                                  b"")},
                        {"jobs.ashbyhq.com": ["10.0.0.9"]})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://jobs.lever.co/northwind/j", fetch)
    assert e.value.code == "url_not_allowed" and fetch.calls == ["https://jobs.lever.co/northwind/j"]


def test_redirect_loop_stops():
    loop = FakeFetcher({f"https://jobs.lever.co/northwind/{i}": I.FetchResult(302, {"location": f"{i + 1}"}, b"")
                        for i in range(10)})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://jobs.lever.co/northwind/0", loop)
    assert e.value.code == "url_unreadable" and len(loop.calls) == I.MAX_REDIRECTS + 1


def test_page_size_cap_and_unreadable_pages():
    huge = b"a" * (I.MAX_PAGE_BYTES + 1)
    big = FakeFetcher({"https://jobs.lever.co/northwind/big": I.FetchResult(200, {"content-type": "text/html"}, huge)})
    with pytest.raises(AppError) as e:
        I.fetch_url("https://jobs.lever.co/northwind/big", big)
    assert e.value.code == "page_too_large"
    cases = {
        "https://jobs.lever.co/northwind/login": html("<html><body><h1>Sign in to see this job</h1><form>Email</form>"
                                            "</body></html>"),
        "https://jobs.lever.co/northwind/empty": html("<html><body><script>app()</script></body></html>"),
        "https://jobs.lever.co/northwind/403": html("Forbidden", 403),
        "https://jobs.lever.co/northwind/png": I.FetchResult(200, {"content-type": "image/png"}, b"\x89PNG"),
    }
    for url in [*cases, "https://jobs.lever.co/northwind/missing"]:
        with pytest.raises(AppError) as e:
            I.fetch_url(url, FakeFetcher(cases))
        assert e.value.code == "url_unreadable", url


def test_network_error_is_friendly():
    class Boom(FakeFetcher):
        def get(self, url, ip, max_bytes, timeout):
            raise TimeoutError("slow")

    with pytest.raises(AppError) as e:
        I.fetch_url(LEVER, Boom({}))
    assert e.value.code == "url_unreadable" and "paste the text" in e.value.message.lower()


@pytest.mark.parametrize("url", ["https://jobs.lever.co/northwind", "https://jobs.ashbyhq.com/northwind/",
                                 "https://jobs.smartrecruiters.com/Northwind", "https://jobs.lever.co/"])
def test_a_board_listing_is_not_one_job(url):
    """A board's list of jobs would be scored as one job titled "Northwind jobs": ask for one job's link."""
    fetch = FakeFetcher({})
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.code == "url_unreadable" and "one job" in e.value.message and fetch.calls == []


def test_unresolvable_host():
    class NoDns(FakeFetcher):
        def resolve(self, host):
            return []

    with pytest.raises(AppError) as e:
        I.fetch_url(LEVER, NoDns({}))
    assert e.value.code == "url_unreadable"


# ------------------------------------------------------------------ Greenhouse: read through its public job API
GH_JOB = {
    "id": 123, "title": "Junior Data Analyst", "company_name": "Northwind Example Co",
    "location": {"name": "Ottawa, ON"}, "absolute_url": "https://careers.northwind.example/job?gh_jid=123",
    # Greenhouse escapes the HTML inside the JSON string.
    "content": "&lt;p&gt;We want SQL, Power BI and Excel.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Bachelor degree&lt;/li&gt;"
               "&lt;li&gt;2 years of experience&lt;/li&gt;&lt;/ul&gt;&lt;script&gt;alert(1)&lt;/script&gt;",
}


def gh_api(token="northwind", job_id=123):
    return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{job_id}"


@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/northwind/jobs/123",
    "https://job-boards.greenhouse.io/northwind/jobs/123?gh_src=abc",
    "https://boards.greenhouse.io/embed/job_app?for=northwind&token=123",
    "https://job-boards.greenhouse.io/embed/job_app?token=123&for=northwind",
])
def test_greenhouse_links_are_read_from_the_job_api(url):
    """Greenhouse job pages often redirect to the company's own careers site (off the allowlist, and often
    behind a bot check), so a Greenhouse link is read from the same public API the ingest adapter uses."""
    fetch = FakeFetcher({gh_api(): I.FetchResult(200, {"content-type": "application/json"},
                                                 json.dumps(GH_JOB).encode())})
    got = I.fetch_url(url, fetch)
    assert fetch.calls == [gh_api()]
    assert got.kind == "url" and got.url == url
    assert got.title == "Junior Data Analyst" and got.company == "Northwind Example Co"
    assert "Ottawa, ON" in got.text and "Bachelor degree" in got.text
    assert "<p>" not in got.text and "alert(1)" not in got.text


@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/northwind",  # the board, not one job
    "https://job-boards.greenhouse.io/northwind/jobs/not-a-number",
    "https://boards.greenhouse.io/embed/job_app?for=northwind",
])
def test_greenhouse_link_without_a_job_id(url):
    fetch = FakeFetcher({})
    with pytest.raises(AppError) as e:
        I.fetch_url(url, fetch)
    assert e.value.code == "url_unreadable" and fetch.calls == []


def test_greenhouse_missing_job_or_bad_json():
    for page in (I.FetchResult(404, {}, b""), I.FetchResult(200, {"content-type": "application/json"}, b"{oops")):
        with pytest.raises(AppError) as e:
            I.fetch_url("https://boards.greenhouse.io/northwind/jobs/123", FakeFetcher({gh_api(): page}))
        assert e.value.code == "url_unreadable"


# ------------------------------------------------------------------ the real fetcher pins the checked address
def test_http_fetcher_connects_to_the_pinned_address_with_host_and_sni():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<p>ok</p>")

    fetcher = I.HttpFetcher(transport=httpx.MockTransport(handler))
    res = fetcher.get("https://jobs.lever.co/northwind/1?x=1", "104.16.1.1", 1000, 5.0)
    assert res.status == 200 and res.body == b"<p>ok</p>"
    req = seen[0]
    assert req.url.host == "104.16.1.1" and req.url.path == "/northwind/1" and req.url.query == b"x=1"
    assert req.headers["host"] == "jobs.lever.co"  # the server sees the board's name
    assert req.extensions["sni_hostname"] == "jobs.lever.co"  # TLS checks the certificate against the name
    v6 = fetcher.get("https://jobs.lever.co/a", "2606:4700::1", 1000, 5.0)
    assert v6.status == 200 and seen[1].url.host == "2606:4700::1"


def test_http_fetcher_stops_at_the_size_cap_and_the_total_deadline():
    def handler(request):
        return httpx.Response(200, content=iter([b"x" * 400] * 50))  # streamed in chunks

    fetcher = I.HttpFetcher(transport=httpx.MockTransport(handler))
    assert len(fetcher.get("https://jobs.lever.co/a", "104.16.1.1", 1000, 5.0).body) <= 1400
    with pytest.raises(TimeoutError):
        fetcher.get("https://jobs.lever.co/a", "104.16.1.1", 10**9, 0.0)  # a slow drip can't outlast the deadline


# ------------------------------------------------------------------ pasted HTML
def test_pasted_html_is_read_as_html_without_running_anything():
    got = I.intake(PAGE, None, None, None, FakeFetcher({}))
    assert got.kind == "html" and got.title == "Junior Data Analyst"
    assert "do not read" not in got.text and "<p>" not in got.text and "SQL, Power BI and Excel" in got.text


def test_pasted_fragment_and_jsonld_page_are_html_but_prose_with_a_tag_is_text():
    fragment = "<div><h2>Junior Data Analyst</h2><p>" + POSTING + "</p></div>"
    assert I.intake(fragment, None, None, None, FakeFetcher({})).kind == "html"
    prose = POSTING + "\nApply by email: <jobs at northwind dot example>"
    assert I.intake(prose, None, None, None, FakeFetcher({})).kind == "text"
