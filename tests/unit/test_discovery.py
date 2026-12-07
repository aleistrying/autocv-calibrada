"""Company discovery (experiment): safety rules, parsing, proposals and one offline end-to-end query.

Every test uses a fake transport (a dict of pages) and the fake model: no network, no Ollama.
"""

import json
import re

from ingest.discovery import ats, catalog, companies, llm, pages, search
from ingest.discovery.net import Response, Web
from ingest.discovery.run import Limits, Query, cached_searcher, run_query
from ingest.normalize import normalize
from ingest.sources.local_file import LocalFileSource

PUBLIC_IP = "93.184.216.34"


class FakeTransport:
    """Pages by URL (exact, else without the query string); every host resolves to a public address unless
    listed in `addresses`. Records every URL requested."""

    def __init__(self, pages_by_url: dict, addresses: dict | None = None):
        self.pages = pages_by_url
        self.addresses = addresses or {}
        self.sent: list[str] = []

    def resolve(self, host):
        return self.addresses.get(host, [PUBLIC_IP])

    def get(self, url, ip, max_bytes, timeout):
        self.sent.append(url)
        hit = self.pages.get(url, self.pages.get(url.split("?")[0]))
        if hit is None:
            return Response(404, {}, b"not found")
        status, body, *headers = hit
        body = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode()
        return Response(status, headers[0] if headers else {"content-type": "text/html"}, body)


def make_web(pages_by_url, addresses=None, **kw):
    clock = {"t": 0.0}
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        clock["t"] += s

    web = Web(transport=FakeTransport(pages_by_url, addresses), clock=lambda: clock["t"], sleep=sleep, **kw)
    return web, sleeps


# ------------------------------------------------------------------ net.Web: the safety rules
def test_web_refuses_http_userinfo_odd_ports_and_private_addresses():
    web, _ = make_web({"https://ok.example/": (200, "<p>hi</p>")},
                      addresses={"intranet.example": ["10.0.0.5"], "meta.example": ["169.254.169.254"],
                                 "mixed.example": [PUBLIC_IP, "127.0.0.1"]})
    assert web.get("http://ok.example/") is None
    assert web.get("https://user:pw@ok.example/") is None
    assert web.get("https://ok.example:8443/") is None
    for host in ("intranet.example", "meta.example", "mixed.example"):
        assert web.get(f"https://{host}/") is None
    assert web.refused["not_https"] == 1 and web.refused["not_allowed"] == 2 and web.refused["private_address"] == 3
    assert web.transport.sent == []  # nothing was sent, not even robots.txt
    assert web.get("https://ok.example/").status == 200


def test_web_obeys_robots_txt_and_reads_it_once_per_host():
    robots = "User-agent: *\nDisallow: /private\n\nUser-agent: AutoCV-Calibrada-discovery\nDisallow: /jobs/secret"
    web, _ = make_web({"https://site.example/robots.txt": (200, robots), "https://site.example/jobs/1": (200, "x")})
    assert web.get("https://site.example/jobs/secret") is None
    assert web.get("https://site.example/jobs/1").status == 200
    assert web.refused["robots_txt"] == 1
    assert web.transport.sent.count("https://site.example/robots.txt") == 1
    assert "https://site.example/jobs/secret" not in web.transport.sent


def test_robots_5xx_disallows_everything_and_4xx_allows():
    web, _ = make_web({"https://down.example/robots.txt": (503, "busy"), "https://down.example/": (200, "x"),
                       "https://open.example/": (200, "x")})
    assert web.get("https://down.example/") is None
    assert web.get("https://open.example/").status == 200  # robots.txt 404 -> allowed


def test_web_waits_one_second_per_host_and_not_across_hosts():
    web, sleeps = make_web({"https://a.example/1": (200, "x"), "https://a.example/2": (200, "x"),
                            "https://b.example/1": (200, "x")})
    web.get("https://a.example/1")  # robots.txt, then /1 one second later
    web.get("https://a.example/2")
    assert sleeps == [1.0, 1.0]
    web.get("https://b.example/1")  # a new host: its first request (robots.txt) does not wait
    assert sleeps == [1.0, 1.0, 1.0]
    assert web.requests == {"a.example": 3, "b.example": 2}


def test_429_blocks_the_host_for_the_rest_of_the_run():
    web, _ = make_web({"https://busy.example/a": (429, "slow down"), "https://busy.example/b": (200, "x")})
    assert web.get("https://busy.example/a") is None
    assert web.get("https://busy.example/b") is None
    assert "busy.example" in web.blocked and "https://busy.example/b" not in web.transport.sent


def test_a_redirect_to_a_private_address_is_refused():
    web, _ = make_web({"https://pub.example/go": (302, "", {"location": "https://inside.example/admin"})},
                      addresses={"inside.example": ["192.168.1.1"]})
    assert web.get("https://pub.example/go") is None
    assert web.refused["private_address"] == 1


def test_get_json_raises_like_raise_for_status():
    web, _ = make_web({"https://api.example/x": (200, {"a": 1})})
    assert web.get_json("https://api.example/x") == {"a": 1}
    try:
        web.get_json("https://api.example/missing")
    except Exception as e:  # noqa: BLE001
        assert "404" in str(e)
    else:
        raise AssertionError("expected a FetchError")


# ------------------------------------------------------------------ search
SERP = """
<div class="result"><a class="result__a"
  href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fduckduckgo.com%2Fy.js%3Fad">Ad</a></div>
<div class="result"><a class="result__a"
  href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fca.indeed.com%2Fq-nurse.html&amp;rut=1">Indeed</a></div>
<div class="result"><a class="result__a"
  href="https://clinic.example/careers/psychometrist">Psychometrist - Brain Clinic</a>
<a class="result__snippet">Join our team</a></div>
<div class="result"><a class="result__a" href="https://job-boards.greenhouse.io/acmehealth/jobs/123">RN - Acme</a></div>
"""


def test_search_results_unwrap_redirects_and_drop_ads():
    results = search.parse_results(SERP)
    assert [r.url for r in results] == ["https://ca.indeed.com/q-nurse.html",
                                        "https://clinic.example/careers/psychometrist",
                                        "https://job-boards.greenhouse.io/acmehealth/jobs/123"]
    assert results[1].title == "Psychometrist - Brain Clinic" and results[1].snippet == "Join our team"


def test_search_stops_on_a_bot_check():
    web, _ = make_web({search.ENGINE: (202, '<div class="anomaly-modal">are you a robot</div>')})
    assert search.search(web, "nurse Ottawa") == []
    assert search.ENGINE_HOST in web.blocked
    assert search.search(web, "nurse Toronto") == [] and len(web.transport.sent) == 2  # robots + 1 query


def test_cached_searcher_never_repeats_a_query(tmp_path):
    web, _ = make_web({search.ENGINE: (200, SERP)})
    cache = tmp_path / "cache.json"
    first = cached_searcher(web, cache)("rn ottawa", 10)
    again = cached_searcher(web, cache)("rn ottawa", 10)  # a new run reads the file
    assert [r.url for r in first] == [r.url for r in again]
    assert web.transport.sent.count(search.ENGINE + "?q=rn+ottawa&kl=ca-en") == 1


# ------------------------------------------------------------------ ATS
def test_detect_finds_ats_and_public_sector_links():
    html = ('<a href="https://boards.greenhouse.io/embed/job_board?for=acme">x</a>'
            '<a href="https://acme.wd3.myworkdayjobs.com/en-US/External">x</a>'
            '<a href="https://jobs.lever.co/beta-co/abc">x</a><a href="https://www.gojobs.gov.on.ca/Jobs.aspx">x</a>'
            '<a href="https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page2440">x</a>'
            '<a href="https://boards.greenhouse.io/embed">x</a>')
    assert ats.detect(html) == [("greenhouse", "acme"), ("lever", "beta-co"), ("workday", "acme"),
                                ("gc_jobs", "emploisfp-psjobs.cfp-psc.gc.ca"), ("ontario_ops", "gojobs.gov.on.ca")]


def test_slug_guesses():
    assert ats.slug_guesses("Unity Health Toronto", "unityhealth.to") == ["unityhealth", "unityhealthtoronto",
                                                                          "unity-health-toronto"]
    assert ats.slug_guesses("Acme Inc.", None) == ["acme"]
    assert ats.slug_guesses("Café & Co", None, limit=2) == ["cafeand", "cafe-and"]


def test_probe_reads_each_api_and_smartrecruiters_needs_postings():
    web, _ = make_web({
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": (200, {"jobs": [{"id": 1}, {"id": 2}]}),
        "https://api.lever.co/v0/postings/acme": (200, []),
        "https://api.smartrecruiters.com/v1/companies/acme/postings": (200, {"totalFound": 0, "content": []}),
    })
    assert ats.probe(web, "greenhouse", "acme") == 2
    assert not ats.probe(web, "lever", "acme")
    assert ats.probe(web, "ashby", "acme") is None  # 404
    assert ats.probe(web, "smartrecruiters", "acme") is None


def test_board_found_by_a_slug_guess_must_name_the_employer():
    from ingest.contracts import RawPosting

    other = RawPosting(source="greenhouse", source_id="x:1", title="IT Support Intern", company="indie Inc. Interns",
                       description_html="<p>Join indie as an intern in Aliso Viejo.</p>")
    ours = RawPosting(source="greenhouse", source_id="x:2", title="RN", company="x",
                      description_html="<p>The Children's Hospital of Eastern Ontario (CHEO) is hiring.</p>")
    assert not ats.board_is_theirs("University of Toronto", "utoronto.ca", [other])
    assert ats.board_is_theirs("CHEO", None, [ours])
    assert ats.board_is_theirs("Children's Hospital of Eastern Ontario (CHEO)", None, [ours])


# ------------------------------------------------------------------ pages
POSTING_PAGE = """<html><head><title>Psychometrist | Brain Clinic</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [{"@type": "Organization"},
 {"@type": "JobPosting", "title": "Psychometrist (Full-time)", "datePosted": "2026-12-01",
  "hiringOrganization": {"@type": "Organization", "name": "Brain Clinic"},
  "jobLocation": {"@type": "Place", "address": {"addressLocality": "Toronto", "addressRegion": "ON",
                  "addressCountry": "CA"}},
  "description": "<p>Administer and score psychological tests. Master's in psychology. $32-$38 per hour.</p>"}]}
</script></head><body><h1>Psychometrist</h1><p>Apply now</p></body></html>"""


def test_jsonld_posting_becomes_a_normalized_posting():
    parsed = pages.parse("https://clinic.example/careers/psychometrist", POSTING_PAGE)
    verdict = pages.classify_page(parsed, llm=None)
    assert verdict["kind"] == "posting" and verdict["method"] == "jsonld"
    raw = pages.jsonld_to_raw(verdict["postings"][0], parsed.url)
    n = normalize(raw)
    assert (n.title, n.company, n.city, n.province, n.source) == ("Psychometrist (Full-time)", "Brain Clinic",
                                                                  "Toronto", "ON", "discovery")
    assert n.salary_min == 32 and n.salary_unit == "hour" and "psychological tests" in n.description


def test_classify_uses_the_model_only_without_jsonld():
    page = pages.parse("https://x.example/a", "<title>Salaries for nurses</title><p>Average pay is $40.</p>")
    calls = []

    def fake(prompt):
        calls.append(prompt)
        return json.dumps({"kind": "neither"})

    assert pages.classify_page(page, fake)["kind"] == "neither" and len(calls) == 1
    assert "Salaries for nurses" in calls[0]
    listing = pages.parse("https://x.example/jobs", "".join(f'<a href="/jobs/role-{i}">Role {i}</a>' for i in range(4)))
    assert pages.classify_page(listing, None) == {"kind": "listing", "method": "heuristic", "postings": []}
    bad = pages.classify_page(page, lambda _p: "not json at all")
    assert bad["kind"] == "neither" and bad["method"] == "llm"


def test_careers_links_prefer_the_employers_own_jobs_page():
    home = pages.parse("https://www.uni.example/", '<a href="/alumni/career-support">Careers support</a>'
                                                   '<a href="/study/career-centre">Career centre</a>'
                                                   '<a href="/about">About</a><a href="/hr/apply-jobs">Work with us</a>'
                                                   '<a href="/careers/">Careers</a>')
    assert pages.careers_links(home) == ["https://www.uni.example/hr/apply-jobs", "https://www.uni.example/careers/"]


# ------------------------------------------------------------------ proposals
def test_company_proposals_from_the_model_and_search_are_merged():
    fake = llm.fake({'"registered nurse"': {"companies": [
        {"name": "The Ottawa Hospital", "website": "https://www.ottawahospital.on.ca/en/", "type": "hospital"},
        {"name": "Acme Health Inc.", "website": "not a domain", "type": "company"}, {"name": ""}]}})
    from_llm = companies.from_llm(fake, "registered nurse", "Ottawa")
    assert [(c.name, c.domain) for c in from_llm] == [("The Ottawa Hospital", "ottawahospital.on.ca"),
                                                      ("Acme Health Inc.", None)]
    from_search = companies.from_search([
        search.Result("https://ca.indeed.com/q-rn.html", "RN jobs"),
        search.Result("https://www.ottawahospital.on.ca/en/careers/", "Careers - The Ottawa Hospital"),
        search.Result("https://jobs.lever.co/acmehealth/1", "RN - Acme")])
    assert [c.name for c in from_search] == ["The Ottawa Hospital", "acmehealth"]
    merged = companies.merge(from_llm, from_search)
    assert len(merged) == 3
    assert merged[0].sources == {"llm", "search"}
    assert companies.merge(from_llm)[1].ats_hint is None
    assert companies.from_llm(lambda _p: "nonsense", "rn", "Ottawa") == []


def test_catalog_lists_every_board_and_proposes_matching_employers(tmp_path):
    (tmp_path / "boards.yaml").write_text("greenhouse:\n  - {token: acme, company: Acme}\n"
                                          "lever:\n  enabled: true\n  companies:\n"
                                          "    - {company: beta, display_name: Beta}\n")
    cat = catalog.load([tmp_path / "boards.yaml"])
    assert cat.has_board("greenhouse", "ACME") and cat.has_board("lever", "beta") and cat.has_company("Acme Inc.")
    cat.postings = [{"kind": "greenhouse", "slug": "acme", "title": "Registered Nurse", "company": "Acme",
                     "city": "Ottawa"}, {"kind": "greenhouse", "slug": "acme", "title": "Registered Nurse",
                                         "company": "Acme", "city": "Calgary"}]
    found = catalog.proposals(cat, re.compile("nurse", re.I), ["Ottawa"])
    assert [(c.name, c.ats_hint) for c in found] == [("Acme", ("greenhouse", "acme"))]


# ------------------------------------------------------------------ one query, end to end, offline
def _gh_job(i, title, location, text="Acme Health is hiring."):
    return {"id": i, "title": title, "location": {"name": location}, "content": f"<p>{text}</p>",
            "absolute_url": f"https://job-boards.greenhouse.io/acmehealth/jobs/{i}", "company_name": "Acme Health",
            "first_published": "2026-12-01T00:00:00-05:00"}


def test_run_query_end_to_end_offline(tmp_path):
    serp = ('<a class="result__a" href="https://www.ottawahospital.on.ca/en/careers/">Careers - The Ottawa Hospital</a>'
            '<a class="result__a" href="https://ca.linkedin.com/jobs/rn">LinkedIn</a>'
            '<a class="result__a" href="https://clinic.example/jobs/rn-1">RN - Clinic</a>')
    rn_page = POSTING_PAGE.replace("Psychometrist (Full-time)", "Registered Nurse").replace("Toronto", "Ottawa")
    web, _ = make_web({
        search.ENGINE: (200, serp),
        "https://www.ottawahospital.on.ca/en/careers/": (200, "<title>Careers</title><p>Nursing careers</p>"),
        "https://ottawahospital.on.ca/": (200, '<a href="https://www.ottawahospital.on.ca/en/careers/">Careers</a>'
                                               '<a href="https://boards.greenhouse.io/embed/job_board?for=acmehealth">'
                                               'Jobs</a>'),
        "https://acmehealth.example/": (200, '<a href="/careers">Careers</a>'),
        "https://acmehealth.example/careers": (200, '<script src="https://boards.greenhouse.io/embed/job_board/js?'
                                                    'for=acmehealth"></script>'),
        "https://boards-api.greenhouse.io/v1/boards/acmehealth/jobs": (200, {"jobs": [
            _gh_job(1, "Registered Nurse - ICU", "Ottawa, ON"), _gh_job(2, "Payroll Clerk", "Ottawa, ON"),
            _gh_job(3, "Registered Nurse", "Boston, MA")]}),
        "https://clinic.example/jobs/rn-1": (200, rn_page),
    })
    fake = llm.fake({'"registered nurse"': {"companies": [
        {"name": "The Ottawa Hospital", "website": "ottawahospital.on.ca", "type": "hospital"},
        {"name": "Acme Health", "website": "acmehealth.example", "type": "company"}]}})
    cat = catalog.Catalog()
    q = Query("nursing-rn-ottawa", "nursing", "registered nurse", r"registered nurse|\bnurse\b", ["Ottawa"])
    report = run_query(q, web, fake, cat, Limits(), tmp_path)

    assert report["companies_proposed"] == {"llm": 2, "search": 2, "catalog": 0, "merged": 3, "examined": 3}
    assert report["readable_board_found"] == 1 and report["ats_by_type"]["greenhouse"] == 1
    assert report["postings_found"] == 2  # the Boston posting is not Canadian
    assert report["postings_matching"] == 1 and report["matching_not_in_catalog"] == 1
    assert report["click"]["links_followed"] == 2  # LinkedIn is never followed
    assert report["click"]["postings_matching"] == 1 and report["click"]["by_kind"]["posting"] == 1
    assert report["requests"] == len(web.transport.sent)
    assert not any("linkedin" in u for u in web.transport.sent)

    rows = [json.loads(line) for line in (tmp_path / q.id / "postings.jsonl").read_text().splitlines()]
    assert {r["title"] for r in rows if r["match"]} == {"Registered Nurse - ICU", "Registered Nurse"}
    local = LocalFileSource(tmp_path / q.id / "matched.local.jsonl")
    assert sorted(r.title for r in local.fetch()) == ["Registered Nurse", "Registered Nurse - ICU"]

    cat.boards.add(("greenhouse", "acmehealth"))  # once the board is in the catalog, it adds nothing new
    web2, _ = make_web(web.transport.pages)
    again = run_query(q, web2, fake, cat, Limits(), tmp_path / "again")
    assert again["postings_matching"] == 1 and again["matching_not_in_catalog"] == 0


def test_a_redirect_to_plain_http_is_asked_for_over_https():
    web, _ = make_web({"https://old.example/": (301, "", {"location": "http://www.old.example/"}),
                       "https://www.old.example/": (200, "<p>home</p>")})
    page = web.get("https://old.example/")
    assert page.status == 200 and page.url == "https://www.old.example/"
    assert not any(u.startswith("http://") for u in web.transport.sent)


MICRODATA_PAGE = """<html><body><div itemscope itemtype="http://schema.org/JobPosting">
<h1 itemprop="title">Data Analyst, Advancement</h1><meta itemprop="datePosted" content="2026-12-02">
<span itemprop="hiringOrganization">University of Toronto https://www.utoronto.ca</span>
<div itemprop="jobLocation" itemscope itemtype="http://schema.org/Place"><div itemprop="address" itemscope
 itemtype="http://schema.org/PostalAddress"><meta itemprop="addressLocality" content="Toronto">
<meta itemprop="addressRegion" content="ON"><meta itemprop="addressCountry" content="CA"></div></div>
<img src="x.png"><div itemprop="description"><p>Build dashboards in SQL and Power BI.</p><br><p>Two years.</p></div>
</div><footer>Contact us</footer></body></html>"""


def test_microdata_jobposting_reads_like_jsonld():
    parsed = pages.parse("https://jobs.uni.example/job/Data-Analyst/608000017/", MICRODATA_PAGE)
    found = pages.job_postings(parsed)
    assert len(found) == 1
    n = normalize(pages.jsonld_to_raw(found[0], parsed.url))
    assert (n.title, n.company, n.city, n.province) == ("Data Analyst, Advancement", "University of Toronto",
                                                        "Toronto", "ON")
    assert "Power BI" in n.description and "Contact us" not in n.description
    assert n.published_at.date().isoformat() == "2026-12-02"


def test_job_links_put_the_role_first_and_listing_links_are_found():
    html = ('<a href="/job/Professor-of-Medicine/607843617/">Prof</a>'
            '<a href="/job/Data-Analyst-Advancement/608000017/">x</a>'
            '<a href="/go/Staff-Opportunities/2/">Staff Opportunities</a>')
    page = pages.parse("https://jobs.uni.example/go/All/1/", html)
    assert pages.job_links(page, 1, re.compile("data analyst", re.I)) == [
        "https://jobs.uni.example/job/Data-Analyst-Advancement/608000017/"]
    assert pages.listing_links(page) == ["https://jobs.uni.example/go/Staff-Opportunities/2/"]


def test_a_guessed_domain_that_lands_elsewhere_is_not_the_employer():
    assert companies.same_site("td.com", "https://www.td.com/ca/en", "TD Bank")
    assert companies.same_site("uhn.ca", "https://www.uhn.ca/", "University Health Network")
    assert not companies.same_site("rbccorp.com", "https://vantagemedtech.com/careers/", "RBC")


def test_an_unreachable_model_answers_nothing_instead_of_stopping_the_run():
    calls = []
    ask = llm.ollama(url="http://127.0.0.1:9/api/chat", timeout_s=1, calls=calls)  # port 9: nothing listens
    assert ask("hello") == "{}"
    assert calls[0]["error"] and calls[0]["reply_chars"] == 0
    assert companies.from_llm(ask, "nurse", "Ottawa") == []


def test_a_closed_job_page_is_not_a_posting_and_the_model_is_not_asked():
    page = pages.parse("https://careers.example/job/1", "<title>Staff Accountant</title><p>Staff Accountant</p>"
                                                        "<p>The Job is no longer available.</p>")
    verdict = pages.classify_page(page, lambda _p: (_ for _ in ()).throw(AssertionError("model asked")))
    assert verdict["kind"] == "neither" and verdict["method"] == "closed_notice"
