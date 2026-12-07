"""Company discovery, headless mode: the fallback fetcher's safety rules, bot checks, the Workday and Oracle job
endpoints, and one offline end-to-end query.

A fake transport (a dict of pages) and a fake browser (fixed "rendered" HTML) stand in for the network and for
Chromium: no browser, no network, no Ollama.
"""

import json

from ingest.discovery import ats, catalog, headless, llm
from ingest.discovery.headless import Headless, SubRequest
from ingest.discovery.net import Response, Web, bot_check
from ingest.discovery.run import Fetcher, Limits, Query, run_query

PUBLIC_IP = "93.184.216.34"


class FakeTransport:
    """Pages by URL (exact, else without the query string), GET and POST; every host public unless listed."""

    def __init__(self, pages_by_url: dict, addresses: dict | None = None):
        self.pages = pages_by_url
        self.addresses = addresses or {}
        self.sent: list[str] = []
        self.posted: list[tuple[str, dict]] = []

    def resolve(self, host):
        return self.addresses.get(host, [PUBLIC_IP])

    def _answer(self, url):
        hit = self.pages.get(url, self.pages.get(url.split("?")[0]))
        if hit is None:
            return Response(404, {}, b"not found")
        status, body, *headers = hit
        body = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode()
        return Response(status, headers[0] if headers else {"content-type": "text/html"}, body)

    def get(self, url, ip, max_bytes, timeout):
        self.sent.append(url)
        return self._answer(url)

    def post(self, url, ip, body, content_type, max_bytes, timeout):
        self.sent.append(url)
        self.posted.append((url, json.loads(body)))
        return self._answer(url)


class FakeBrowser:
    """"Renders" a page: asks `fetch` for each sub-request listed for that URL (recording what it got), then
    returns the HTML listed for that URL (the given document when none is listed)."""

    def __init__(self, rendered: dict | None = None, subrequests: dict | None = None):
        self.rendered = rendered or {}
        self.subrequests = subrequests or {}
        self.calls: list[tuple[str, bytes]] = []
        self.loaded: dict[str, bool] = {}

    def render(self, url, html, fetch, timeout_s):
        self.calls.append((url, html))
        for req in self.subrequests.get(url, []):
            self.loaded[req.url] = fetch(req) is not None
        return self.rendered.get(url, html.decode())

    def close(self):
        pass


def make(pages_by_url, addresses=None, rendered=None, subrequests=None):
    clock = {"t": 0.0}

    def sleep(s):
        clock["t"] += s

    web = Web(transport=FakeTransport(pages_by_url, addresses), clock=lambda: clock["t"], sleep=sleep)
    browser = FakeBrowser(rendered, subrequests)
    return web, Headless(web, browser, clock=lambda: clock["t"]), browser


SHELL = '<html><head><script src="/app.js"></script></head><body><div id="root"></div>' \
        '<noscript>Please enable JavaScript</noscript></body></html>'
LISTING = '<html><body><h1>Current opportunities</h1>' \
          '<a href="https://careers.clinic.example/job/registered-nurse-icu/1001">Registered Nurse - ICU</a>' \
          '<a href="https://careers.clinic.example/job/porter/1002">Porter</a></body></html>'
RN_POSTING = json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": "Registered Nurse - ICU",
                         "hiringOrganization": {"name": "Clinic Health"}, "description": "<p>ICU nursing.</p>",
                         "jobLocation": {"address": {"addressLocality": "Ottawa", "addressRegion": "ON",
                                                     "addressCountry": "CA"}}})


# ------------------------------------------------------------------ when the browser is used
def test_a_page_with_content_is_never_rendered_and_a_js_shell_is_rendered_without_a_second_request():
    web, hl, browser = make({"https://a.example/careers": (200, "<p>" + "We are hiring. " * 60 + "</p>"),
                             "https://b.example/careers": (200, SHELL)},
                            rendered={"https://b.example/careers": LISTING})
    fetch = Fetcher(web, hl)
    assert not fetch("https://a.example/careers").rendered
    page = fetch("https://b.example/careers")
    assert page.rendered and "Registered Nurse" in page.text
    assert [u for u, _ in browser.calls] == ["https://b.example/careers"]
    assert browser.calls[0][1] == SHELL.encode()  # the browser got the plain fetch's body: no second request
    assert web.transport.sent.count("https://b.example/careers") == 1


def test_an_ats_known_to_need_javascript_goes_straight_to_the_browser():
    web, hl, browser = make({"https://acme.taleo.net/careersection/2/jobsearch.ftl": (200, "<p>x</p>")})
    assert headless.needs_js("https://acme.taleo.net/careersection/2/jobsearch.ftl")
    assert headless.needs_js("https://acme.wd3.myworkdayjobs.com/en-US/Acme")
    assert not headless.needs_js("https://www.acme.example/careers")
    Fetcher(web, hl)("https://acme.taleo.net/careersection/2/jobsearch.ftl")
    assert len(browser.calls) == 1 and web.transport.sent.count(
        "https://acme.taleo.net/careersection/2/jobsearch.ftl") == 1


# ------------------------------------------------------------------ robots.txt first, for both fetchers
def test_robots_txt_is_read_first_and_a_disallowed_page_is_opened_by_neither_fetcher():
    robots = "User-agent: *\nDisallow: /careers"
    web, hl, browser = make({"https://site.example/robots.txt": (200, robots),
                             "https://site.example/careers": (200, SHELL)})
    assert Fetcher(web, hl)("https://site.example/careers") is None
    assert hl.render("https://site.example/careers") is None
    assert web.transport.sent == ["https://site.example/robots.txt"]  # robots.txt first, and only it
    assert browser.calls == [] and web.refused["robots_txt"] == 2


def test_an_unreadable_robots_txt_counts_apart_from_a_disallowing_one():
    web, hl, _ = make({"https://busy.example/robots.txt": (429, "Security Check"),
                       "https://down.example/robots.txt": (503, "x")})
    assert web.get("https://busy.example/jobs") is None and web.get("https://down.example/jobs") is None
    assert web.robots_state == {"busy.example": "429", "down.example": "unreachable"}
    assert web.refused["robots_unreachable"] == 2 and "busy.example" in web.blocked


def test_crawl_delay_is_obeyed_and_a_very_long_one_skips_the_host():
    web, _, _ = make({"https://slow.example/robots.txt": (200, "User-agent: *\nCrawl-delay: 10"),
                      "https://slow.example/a": (200, "x"), "https://slow.example/b": (200, "x"),
                      "https://glacial.example/robots.txt": (200, "User-agent: *\nCrawl-delay: 120"),
                      "https://glacial.example/a": (200, "x")})
    sleeps = []
    web.sleep = lambda s: sleeps.append(s)
    web.get("https://slow.example/a")
    web.get("https://slow.example/b")
    assert web.host_intervals["slow.example"] == 10.0 and sleeps[-1] == 10.0
    assert web.get("https://glacial.example/a") is None
    assert web.robots_state["glacial.example"] == "crawl_delay_too_long"


# ------------------------------------------------------------------ what a rendered page may load
def test_sub_requests_only_same_site_or_known_cdns_and_through_every_check():
    url = "https://careers.clinic.example/jobs"
    subs = [SubRequest("https://careers.clinic.example/app.js"),
            SubRequest("https://api.clinic.example/jobs", "POST", "xhr", b"{}", "application/json"),
            SubRequest("https://cdnjs.cloudflare.com/ajax/libs/x.js"),
            SubRequest("https://tracker.example/t.js"),
            SubRequest("https://careers.clinic.example/logo.png", resource_type="image"),
            SubRequest("https://intranet.clinic.example/secret.js"),
            SubRequest("https://careers.clinic.example/private/x.js"),
            SubRequest("http://careers.clinic.example/plain.js")]
    web, hl, browser = make({url: (200, SHELL),
                             "https://careers.clinic.example/robots.txt": (200, "User-agent: *\nDisallow: /private"),
                             "https://careers.clinic.example/app.js": (200, "x"),
                             "https://api.clinic.example/jobs": (200, {"jobs": []}),
                             "https://cdnjs.cloudflare.com/ajax/libs/x.js": (200, "x"),
                             "https://intranet.clinic.example/secret.js": (200, "x")},
                            addresses={"intranet.clinic.example": ["10.1.2.3"]}, subrequests={url: subs})
    assert hl.render(url).rendered
    assert browser.loaded == {
        "https://careers.clinic.example/app.js": True, "https://api.clinic.example/jobs": True,
        "https://cdnjs.cloudflare.com/ajax/libs/x.js": True, "https://tracker.example/t.js": False,
        "https://careers.clinic.example/logo.png": False, "https://intranet.clinic.example/secret.js": False,
        "https://careers.clinic.example/private/x.js": False, "http://careers.clinic.example/plain.js": False}
    assert "https://tracker.example/t.js" not in web.transport.sent
    assert "https://intranet.clinic.example/secret.js" not in web.transport.sent
    assert "https://careers.clinic.example/private/x.js" not in web.transport.sent
    assert web.transport.posted == [("https://api.clinic.example/jobs", {})]
    assert hl.refused == {"other_site": 1, "type_image": 1}
    assert web.refused["sub_private_address"] == 1 and web.refused["sub_robots_txt"] == 1
    assert web.refused["sub_not_https"] == 1
    # the page load is one rate-limited request; its scripts are counted apart
    assert web.requests["careers.clinic.example"] == 2  # robots.txt + the page
    assert web.subrequests["careers.clinic.example"] == 1


def test_on_a_shared_platform_only_the_same_host_counts_as_the_same_site():
    url = "https://acme.wd3.myworkdayjobs.com/Acme"
    subs = [SubRequest("https://acme.wd3.myworkdayjobs.com/app.js"),
            SubRequest("https://other.wd5.myworkdayjobs.com/x.js"),
            SubRequest("https://wd3.myworkdaycdn.com/bundle.js")]
    web, hl, browser = make({url: (200, SHELL), "https://acme.wd3.myworkdayjobs.com/app.js": (200, "x"),
                             "https://wd3.myworkdaycdn.com/bundle.js": (200, "x")}, subrequests={url: subs})
    hl.render(url)
    assert browser.loaded == {"https://acme.wd3.myworkdayjobs.com/app.js": True,
                              "https://other.wd5.myworkdayjobs.com/x.js": False,
                              "https://wd3.myworkdaycdn.com/bundle.js": True}


def test_a_page_may_load_only_so_much():
    url = "https://big.example/jobs"
    subs = [SubRequest(f"https://big.example/m{i}.js") for i in range(headless.MAX_SUBRESOURCES + 5)]
    web, hl, browser = make({url: (200, SHELL), **{s.url: (200, "x") for s in subs}}, subrequests={url: subs})
    hl.render(url)
    assert sum(browser.loaded.values()) == headless.MAX_SUBRESOURCES and hl.refused["page_budget"] == 5


# ------------------------------------------------------------------ bot checks: record and skip, never evade
def test_a_rendered_bot_check_is_recorded_and_the_host_skipped():
    url = "https://jobs.city.example/search"
    web, hl, _ = make({url: (200, SHELL), "https://jobs.city.example/other": (200, "x")},
                      rendered={url: "<html><head><title>Just a moment...</title></head>"
                                     "<body><div class='cf-chl-widget'></div></body></html>"})
    assert hl.render(url) is None
    assert web.bot_checks == {"jobs.city.example": "just a moment"}
    assert web.get("https://jobs.city.example/other") is None
    assert web.refused["host_blocked_bot_check"] == 1


def test_a_plain_bot_check_page_is_caught_and_a_contact_form_captcha_is_not():
    web, _, _ = make({"https://shop.example/careers": (403, "<title>Access Denied</title>Reference #18.2f"),
                      "https://ok.example/careers": (200, "<div class='g-recaptcha'></div><p>"
                                                          + "Our open roles and benefits. " * 80 + "</p>")})
    assert web.get("https://shop.example/careers") is None and "shop.example" in web.bot_checks
    assert web.get("https://ok.example/careers").status == 200
    assert bot_check(200, b"<p>normal page</p>") is None
    assert bot_check(200, b"<div class='g-recaptcha'></div>") == "g-recaptcha"


# ------------------------------------------------------------------ JSON endpoints the pages themselves call
WD = "https://acme.wd3.myworkdayjobs.com"


def test_workday_is_read_from_its_own_job_list_endpoint_when_robots_allows():
    web, _, _ = make({f"{WD}/robots.txt": (200, "User-agent: *\nDisallow: /en-US/Acme/apply"),
                      f"{WD}/wday/cxs/acme/Acme_Careers/jobs": (200, {"total": 1, "jobPostings": [
                          {"title": "Registered Nurse", "externalPath": "/job/Ottawa/Registered-Nurse_R1",
                           "locationsText": "Ottawa, ON", "postedOn": "Posted Today"}]})})
    raws = ats.read_workday(web, f"{WD}/en-US/Acme_Careers/details/x", "registered nurse", "Acme Health")
    assert [(r.title, r.url, r.location_text) for r in raws] == [
        ("Registered Nurse", f"{WD}/Acme_Careers/job/Ottawa/Registered-Nurse_R1", "Ottawa, ON")]
    assert web.transport.posted[0][1]["searchText"] == "registered nurse"


def test_workday_endpoint_is_not_called_when_robots_disallows_it_or_robots_answers_429():
    web, _, _ = make({f"{WD}/robots.txt": (200, "User-agent: *\nDisallow: /wday/"),
                      f"{WD}/wday/cxs/acme/Acme/jobs": (200, {"jobPostings": []})})
    assert ats.read_workday(web, f"{WD}/Acme", "nurse", "Acme") == []
    assert web.transport.posted == [] and web.refused["robots_txt"] == 1
    web, _, _ = make({f"{WD}/robots.txt": (429, "Security Check")})
    assert ats.read_workday(web, f"{WD}/Acme", "nurse", "Acme") == []
    assert web.transport.sent == [f"{WD}/robots.txt"] and web.robots_state["acme.wd3.myworkdayjobs.com"] == "429"


def test_oracle_recruiting_is_read_from_its_requisition_endpoint():
    host = "https://abcd.fa.ocs.oraclecloud.com"
    site = f"{host}/hcmUI/CandidateExperience/en/sites/CLINIC"
    web, _, _ = make({site: (200, '<base href="/x" data-sitenumber="CX_1">'),
                      f"{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions": (200, {"items": [{
                          "requisitionList": [{"Id": "2025", "Title": "Psychologist", "PostedDate": "2026-11-23",
                                               "PrimaryLocation": "Toronto, ON, Canada",
                                               "ShortDescriptionStr": "Assessment and therapy."}]}]})})
    raws = ats.read_oracle(web, site + "/requisitions", "psychologist", "Clinic")
    assert [(r.title, r.url, r.location_text) for r in raws] == [("Psychologist", f"{site}/job/2025",
                                                                  "Toronto, ON, Canada")]
    assert "siteNumber%3DCX_1" in web.transport.sent[-1] and "psychologist" in web.transport.sent[-1]


# ------------------------------------------------------------------ one query, end to end, offline
def test_run_query_with_headless_reads_a_javascript_careers_site(tmp_path):
    careers = "https://clinic.example/careers"
    jobs = "https://careers.clinic.example/jobs"
    pages_by_url = {
        "https://clinic.example/": (200, '<a href="/careers">Careers</a>'),
        careers: (200, "<p>" + "Join a caring team. " * 40 + f'</p><a href="{jobs}">Current opportunities</a>'),
        jobs: (200, SHELL),
        "https://careers.clinic.example/job/registered-nurse-icu/1001": (
            200, f'<script type="application/ld+json">{RN_POSTING}</script>'),
        "https://careers.clinic.example/job/porter/1002": (200, "<p>Porter</p>"),
        "https://botty.example/": (200, '<a href="https://jobs.botty.example/">Careers</a>'),
        "https://jobs.botty.example/": (403, "<title>Attention Required! | Cloudflare</title>"),
    }
    web, hl, browser = make(pages_by_url, rendered={jobs: LISTING})
    fake = llm.fake({'"registered nurse"': {"companies": [
        {"name": "Clinic Health", "website": "www.clinic.example"},
        {"name": "Botty Care", "website": "www.botty.example"}]}})
    q = Query("nursing-rn-ottawa", "nursing", "registered nurse", r"registered nurse|\bnurse\b", ["Ottawa"])
    plain = run_query(q, web, fake, catalog.Catalog(), Limits(), tmp_path / "plain")
    assert plain["postings_matching"] == 0 and browser.calls == []

    web, hl, browser = make(pages_by_url, rendered={jobs: LISTING})
    report = run_query(q, web, fake, catalog.Catalog(), Limits(), tmp_path / "headless", browser=hl)
    assert report["postings_matching"] == 1 and report["matching_not_in_catalog"] == 1
    assert report["postings_by_via"] == {"careers_headless_jsonld": 1}
    # rendered: only pages whose plain answer was (nearly) empty; the careers page had text and was not
    assert [u for u, _ in browser.calls] == ["https://clinic.example/", jobs,
                                             "https://careers.clinic.example/job/porter/1002", "https://botty.example/"]
    assert report["headless"]["pages_rendered"] == 4
    assert report["bot_check_hosts"] == {"jobs.botty.example": "attention required"}
    assert report["requests"] == len(web.transport.sent)


def test_a_rendered_job_page_without_structure_goes_to_the_local_model():
    url = "https://jobs.clinic.example/job/psychometrist/77"
    web, hl, _ = make({url: (200, SHELL)}, rendered={url: "<title>Psychometrist</title><p>Psychometrist, Toronto."
                                                          " Administer and score tests. Apply by Dec 20.</p>"})
    from ingest.discovery.run import _postings_from

    ask = llm.fake({"Psychometrist": {"kind": "posting", "title": "Psychometrist", "company": "",
                                      "location": "Toronto, ON"}})
    found = _postings_from(Fetcher(web, hl), url, "Clinic", llm=ask)
    assert [(r.title, r.company, via) for r, via in found] == [("Psychometrist", "Clinic", "careers_headless_llm")]


def test_cached_model_answers_are_reused_and_empty_ones_are_not_kept(tmp_path):
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return "{}" if "busy" in prompt else '{"companies": []}'

    cached = llm.cached(ask, tmp_path / "llm.json", "m")
    assert cached("nurse") == cached("nurse") == '{"companies": []}'
    cached("busy")
    cached("busy")
    assert asked == ["nurse", "busy", "busy"]
    assert llm.cached(ask, tmp_path / "llm.json", "m")("nurse") and asked.count("nurse") == 1
