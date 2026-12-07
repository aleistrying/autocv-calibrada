"""Run company discovery for (role, area) queries and write the raw data and a report OUTSIDE the repo.

    python -m ingest.discovery.run                          # every DEFAULT_QUERIES entry, live, local model
    python -m ingest.discovery.run --only nursing-rn-ottawa # one query
    python -m ingest.discovery.run --no-llm                 # no model: catalog + search proposals, heuristics
    python -m ingest.discovery.run --no-search              # no web search: model + catalog proposals only
    python -m ingest.discovery.run --clicks-only            # only the search-and-click path

Output (default ~/autocv-local/experiments/discovery/<UTC stamp>/), one folder per query:
    companies.jsonl   every proposed employer: sources, slugs tried, careers page, ATS found, postings read
    postings.jsonl    every posting read, normalised (ingest contract) + role/area/catalog flags + how found
    clicks.jsonl      the web-search-and-click path: one line per result link, its class and yield
    matched.local.jsonl  role+area matches in the LOCAL_POSTINGS_JSONL shape, so the app can load and rank them
    report.json       the counts in docs/EXPERIMENTS.md
and summary.json / summary.md for the whole run. Nothing is written to the database.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

from ingest.contracts import RawPosting
from ingest.discovery import ats, catalog, companies, pages, search
from ingest.discovery import llm as llm_mod
from ingest.discovery.net import Web
from ingest.normalize import normalize

log = logging.getLogger("calibrada.discovery")
DEFAULT_OUT = Path.home() / "autocv-local" / "experiments" / "discovery"
SEARCH_TEMPLATES = ("{role} {city} careers", "{role} jobs {city}")


@dataclass
class Query:
    id: str
    profession: str  # tech, psychology, nursing, ...
    role: str  # what the model and the search are asked for
    title_pattern: str  # which posting titles count as this role (case-insensitive regex)
    cities: list[str]

    @property
    def title_re(self) -> re.Pattern:
        return re.compile(self.title_pattern, re.I)


DEFAULT_QUERIES = [
    Query("tech-data-analyst-toronto", "tech", "data analyst",
          r"\bdata analyst|business intelligence analyst|\bbi analyst|analytics analyst|reporting analyst|"
          r"data and analytics analyst|insights analyst", ["Toronto"]),
    Query("tech-ml-intern-toronto-waterloo", "tech", "machine learning intern",
          r"(machine learning|\bml\b|\bai\b|data scien|deep learning|computer vision|\bnlp\b).*(intern|co-?op|"
          r"student)|(intern|co-?op|student).*(machine learning|\bml\b|\bai\b|data scien)", ["Toronto", "Waterloo"]),
    Query("psych-psychometrist-toronto-ottawa", "psychology", "psychometrist",
          r"psychometri|psychological assistant|psychology assistant|research assistant|research coordinator",
          ["Toronto", "Ottawa"]),
    Query("psych-clinical-toronto-ottawa", "psychology", "clinical psychologist",
          r"psycholog|psychotherap|psychometri|behaviour therapist|behavior therapist", ["Toronto", "Ottawa"]),
    Query("nursing-rn-ottawa", "nursing", "registered nurse",
          r"registered nurse|\brn\b|\bnurse\b|nursing|infirmi", ["Ottawa"]),
    Query("accounting-staff-accountant-toronto", "accounting", "staff accountant",
          r"accountant|accounting (associate|analyst|clerk|specialist|coordinator)|bookkeep|\bcpa\b", ["Toronto"]),
    Query("marketing-coordinator-toronto", "marketing", "marketing coordinator",
          r"marketing (coordinator|specialist|associate|assistant|generalist)|marketing and communications "
          r"(coordinator|specialist)|communications coordinator", ["Toronto"]),
    Query("public-policy-analyst-ottawa", "public sector", "policy analyst",
          r"policy analyst|policy advisor|policy officer|program analyst|analyste des politiques", ["Ottawa"]),
    Query("trade-electrician-toronto", "trades", "electrician",
          r"electrician|electrical apprentice|electrical technician|industrial electrician", ["Toronto"]),
]


@dataclass
class Limits:
    max_companies: int = 25
    slug_guesses: int = 2
    job_links: int = 5  # single-job links followed from one careers page
    clicks: int = 12  # search result links followed per query
    llm_companies: int = 15


@dataclass
class Found:
    """Postings read for one query, with how each was found."""

    rows: list[dict] = field(default_factory=list)
    seen: set = field(default_factory=set)


def in_area(n, cities: list[str]) -> str | None:
    """"city" when the posting is in one of the cities, "remote" for remote-in-Canada, else None."""
    loc = (n.location_text or "").lower()
    if any((n.city or "").lower() == c.lower() or c.lower() in loc for c in cities):
        return "city"
    if n.work_mode == "remote" and n.country == "CA":
        return "remote"
    return None


def _add(found: Found, raw: RawPosting, q: Query, cat: catalog.Catalog, via: str, company: str,
         board: tuple[str, str] | None) -> dict | None:
    n = normalize(raw)
    key = n.url or n.content_hash
    if key in found.seen:
        return None
    found.seen.add(key)
    in_cat = bool(board and cat.has_board(*board)) or cat.has_company(n.company) or cat.has_company(company)
    row = {**n.model_dump(mode="json", exclude={"requirements"}), "query": q.id, "via": via,
           "proposed_company": company, "board": list(board) if board else None,
           "role_match": bool(q.title_re.search(n.title)), "area_match": in_area(n, q.cities),
           "in_catalog": in_cat}
    row["match"] = row["role_match"] and row["area_match"] is not None
    found.rows.append(row)
    return row


def _read_board(web: Web, kind: str, slug: str, name: str) -> list[RawPosting]:
    try:
        return list(ats.adapter(kind, slug, name, web).fetch())
    except Exception as e:  # noqa: BLE001 - one dead board must not stop the run
        log.info("board %s:%s failed (%s)", kind, slug, type(e).__name__)
        return []


def _jsonld_from(web: Web, url: str, fallback: str) -> list[RawPosting]:
    page = web.get(url)
    if page is None or page.status != 200:
        return []
    parsed = pages.parse(page.url, page.text)
    return [r for r in (pages.jsonld_to_raw(jp, page.url, fallback) for jp in pages.job_postings(parsed)) if r]


def examine(c: companies.Company, q: Query, web: Web, cat: catalog.Catalog, found: Found, lim: Limits,
            searcher) -> dict:
    """Find one employer's ATS board and careers page, read its postings, and record what was found."""
    rec = {**c.to_dict(), "slugs_tried": [], "boards": [], "careers_url": None, "ats_detected": [],
           "jsonld_postings": 0, "postings": 0, "matches": 0, "rejected_boards": []}
    boards: list[tuple[str, str]] = []
    read: dict[tuple[str, str], list[RawPosting]] = {}  # boards already read (a guessed board is read to check it)
    if c.ats_hint and c.ats_hint[0] in ats.READABLE:
        boards.append(c.ats_hint)
    elif c.ats_hint:
        rec["ats_detected"].append(list(c.ats_hint))
    if not boards:  # probe the four public APIs with slug guesses; stop at the first board that answers. A guessed
        # board is kept only when its Canadian postings name the employer (slugs collide between companies)
        for slug in ats.slug_guesses(c.name, c.domain, lim.slug_guesses):
            rec["slugs_tried"].append(slug)
            hit = next(((k, slug) for k in ats.READABLE if ats.probe(web, k, slug)), None)
            if hit:
                board_raws = _read_board(web, *hit, c.name)
                if board_raws and ats.board_is_theirs(c.name, c.domain, board_raws):
                    boards.append(hit)
                    read[hit] = board_raws
                else:  # a slug collision (another company's board), or nothing Canadian to check it against
                    rec["rejected_boards"].append(list(hit))
                break
    # careers page: the employer's site (its "Careers" link), else a web search for "<name> careers"
    domain = c.domain
    careers = home = None
    if domain:
        home = web.get(f"https://{domain}/")
        if home is not None and not companies.same_site(domain, home.url, c.name):
            rec["domain_mismatch"] = home.url  # the model's domain redirected to an unrelated site
            home = None
        parsed_home = pages.parse(home.url, home.text) if home is not None and home.status == 200 else None
        candidates = pages.careers_links(parsed_home) if parsed_home else []
        for url in (candidates or [f"https://{domain}/careers"])[:2]:
            page = web.get(url)
            if page is not None and page.status == 200:
                careers = page
                break
        if careers is None and parsed_home and (ats.detect(home.text) or pages.job_postings(parsed_home)):
            careers = home
    site_unreachable = domain is not None and home is None  # e.g. the model gave a domain that does not resolve
    if (domain is None or site_unreachable) and not boards and c.ats_hint is None:
        for r in searcher(f"{c.name} careers", 5):
            if not search.host_in(r.url, search.AGGREGATOR_HOSTS):
                careers = web.get(r.url)
                break
    raws: list[tuple[RawPosting, str, tuple[str, str] | None]] = []
    if careers is not None and careers.status == 200:
        rec["careers_url"] = careers.url
        parsed = pages.parse(careers.url, careers.text)
        detected = ats.detect(careers.text)
        rec["ats_detected"] += [list(d) for d in detected if list(d) not in rec["ats_detected"]]
        for kind, slug in detected:
            if kind in ats.READABLE and slug and (kind, slug) not in boards:
                boards.append((kind, slug))
        direct = [r for r in (pages.jsonld_to_raw(jp, careers.url, c.name) for jp in pages.job_postings(parsed)) if r]
        if not direct and not boards:
            # no readable ATS: open a few single-job links (on the site or its ATS), the role's first, and read their
            # JSON-LD or microdata; when the landing page links no job, go one hop further to its job list
            links = pages.job_links(parsed, lim.job_links, q.title_re)
            listing_urls = pages.listing_links(parsed)
            if any(kind == "successfactors" for kind, _ in detected):
                # a SuccessFactors career site has a plain server-rendered search page: ask it for the role
                host = urlsplit(careers.url).hostname
                listing_urls = [f"https://{host}/search/?{urlencode({'q': q.role})}"] + listing_urls
                links = [u for u in links if q.title_re.search(unquote(u).replace("-", " "))]
            for listing_url in [] if links else listing_urls:
                listing = web.get(listing_url)
                if listing is not None and listing.status == 200:
                    parsed_list = pages.parse(listing.url, listing.text)
                    direct += [r for r in (pages.jsonld_to_raw(jp, listing.url, c.name)
                                           for jp in pages.job_postings(parsed_list)) if r]
                    links = pages.job_links(parsed_list, lim.job_links, q.title_re)
                    if links or direct:
                        break
            if not links and not direct and detected:
                ats_link = next((u for u, _ in parsed.links if ats.detect(u)), None)
                if ats_link:
                    direct += _jsonld_from(web, ats_link, c.name)
            for url in links:
                direct += _jsonld_from(web, url, c.name)
        rec["jsonld_postings"] = len(direct)
        raws += [(r, "careers_jsonld", None) for r in direct]
    for kind, slug in boards[:2]:
        board_raws = read.get((kind, slug)) or _read_board(web, kind, slug, c.name)
        rec["boards"].append([kind, slug])
        raws += [(r, f"ats:{kind}", (kind, slug)) for r in board_raws]
    for raw, via, board in raws:
        row = _add(found, raw, q, cat, via, c.name, board)
        if row:
            rec["postings"] += 1
            rec["matches"] += row["match"]
    return rec


def click_path(results: list[search.Result], q: Query, web: Web, llm, cat: catalog.Catalog, found: Found,
               lim: Limits) -> list[dict]:
    """Follow each search result (no LinkedIn/Indeed/Glassdoor), classify the page and record its yield."""
    out = []
    for r in results:
        if len(out) >= lim.clicks:
            break
        rec = {"url": r.url, "host": search.host_of(r.url), "search_title": r.title, "kind": None, "method": None,
               "postings": 0, "matches": 0, "status": None}
        if search.host_in(r.url, search.SKIP_HOSTS):
            continue
        page = web.get(r.url)
        rec["status"] = page.status if page else "refused"
        if page is None or page.status != 200:
            out.append(rec)
            continue
        parsed = pages.parse(page.url, page.text)
        verdict = pages.classify_page(parsed, llm)
        rec.update(kind=verdict["kind"], method=verdict["method"], page_title=parsed.title[:200])
        raws = [x for x in (pages.jsonld_to_raw(jp, page.url) for jp in verdict["postings"]) if x]
        if verdict["method"] == "llm" and verdict["kind"] == "posting":
            raw = pages.text_to_raw(parsed, verdict)
            raws += [raw] if raw else []
        for raw in raws:
            row = _add(found, raw, q, cat, f"click:{verdict['method']}", raw.company, None)
            if row:
                rec["postings"] += 1
                rec["matches"] += row["match"]
                rec.setdefault("examples", []).append({"title": row["title"], "company": row["company"],
                                                       "location": row["location_text"], "match": row["match"]})
        out.append(rec)
    return out


def cached_searcher(web: Web, cache_path: Path | None):
    """search.search with a JSON cache on disk, so a re-run never repeats a query to the search engine.
    Empty answers (search blocked) are not cached."""
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path and cache_path.exists() else {}

    def run(query: str, limit: int) -> list[search.Result]:
        if query not in cache:
            results = search.search(web, query, limit)
            if not results:
                return []
            cache[query] = [r.__dict__ for r in results]
            if cache_path:
                cache_path.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        return [search.Result(**r) for r in cache[query][:limit]]

    return run


def run_query(q: Query, web: Web, llm, cat: catalog.Catalog, lim: Limits, out_dir: Path, searcher=None,
              companies_step: bool = True) -> dict:
    searcher = searcher or cached_searcher(web, None)
    t0, before = time.monotonic(), Counter(web.requests)
    results: list[search.Result] = []
    for city in q.cities:
        for template in SEARCH_TEMPLATES:
            for r in searcher(template.format(role=q.role, city=city), 10):
                if r.url not in {x.url for x in results}:
                    results.append(r)
    from_llm = companies.from_llm(llm, q.role, " / ".join(q.cities), lim.llm_companies) \
        if llm and companies_step else []
    from_search = companies.from_search(results) if companies_step else []
    from_catalog = catalog.proposals(cat, q.title_re, q.cities) if companies_step else []
    merged = companies.merge(from_llm, from_search, from_catalog)
    found = Found()
    examined = []
    for c in merged[:lim.max_companies]:
        log.info("[%s] %s", q.id, c.name)
        examined.append(examine(c, q, web, cat, found, lim, searcher))
    company_rows = len(found.rows)
    clicks = click_path(results, q, web, llm, cat, found, lim)
    seconds = round(time.monotonic() - t0, 1)
    requests = web.requests - before

    company_posts = found.rows[:company_rows]
    click_posts = found.rows[company_rows:]
    matches = [r for r in company_posts if r["match"]]
    report = {
        "query": q.id, "profession": q.profession, "role": q.role, "cities": q.cities,
        "companies_proposed": {"llm": len(from_llm), "search": len(from_search), "catalog": len(from_catalog),
                               "merged": len(merged), "examined": len(examined)},
        "careers_page_found": sum(1 for e in examined if e["careers_url"]),
        "readable_board_found": sum(1 for e in examined if e["boards"]),
        "ats_by_type": dict(Counter(k for e in examined for k in
                                    {b[0] for b in e["boards"]} | {d[0] for d in e["ats_detected"]})),
        "companies_with_postings": sum(1 for e in examined if e["postings"]),
        "postings_found": len(company_posts),
        "postings_matching": len(matches),
        "matching_not_in_catalog": sum(1 for r in matches if not r["in_catalog"]),
        "matching_by_via": dict(Counter(r["via"] for r in matches)),
        "click": {"links_followed": len(clicks), "by_kind": dict(Counter(str(c["kind"]) for c in clicks)),
                  "pages_with_postings": sum(1 for c in clicks if c["postings"]),
                  "postings_found": len(click_posts), "postings_matching": sum(r["match"] for r in click_posts),
                  "matching_not_in_catalog": sum(r["match"] and not r["in_catalog"] for r in click_posts)},
        "seconds": seconds, "requests": sum(requests.values()), "requests_by_host_top": dict(requests.most_common(8)),
    }
    qdir = out_dir / q.id
    qdir.mkdir(parents=True, exist_ok=True)
    _jsonl(qdir / "companies.jsonl", examined)
    _jsonl(qdir / "postings.jsonl", found.rows)
    _jsonl(qdir / "clicks.jsonl", clicks)
    _jsonl(qdir / "matched.local.jsonl", [_local_row(r) for r in found.rows if r["match"]])
    (qdir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _local_row(r: dict) -> dict:
    """A posting in the LOCAL_POSTINGS_JSONL shape (ingest/sources/local_file.py)."""
    keys = ("url", "title", "company", "location_text", "city", "province", "country", "work_mode", "salary_min",
            "salary_max", "salary_currency", "salary_unit", "description", "published_at", "deadline")
    return {"source_id": f"discovery:{r['source']}:{r['source_id']}", **{k: r.get(k) for k in keys}}


def _jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, default=str) + "\n")


def markdown(reports: list[dict]) -> str:
    head = ("| query | proposed llm/search/catalog (merged) | careers page | readable ATS | ATS types | postings | "
            "match | match not in catalog | clicks: followed / posting pages / postings / match | s | requests |")
    lines = [head, "|" + "---|" * 11]
    for r in reports:
        p, k = r["companies_proposed"], r["click"]
        types = ", ".join(f"{t} {n}" for t, n in sorted(r["ats_by_type"].items(), key=lambda x: -x[1]))
        lines.append(f"| {r['query']} | {p['llm']}/{p['search']}/{p['catalog']} ({p['merged']}) | "
                     f"{r['careers_page_found']}/{p['examined']} | {r['readable_board_found']} | {types or '-'} | "
                     f"{r['postings_found']} | {r['postings_matching']} | {r['matching_not_in_catalog']} | "
                     f"{k['links_followed']} / {k['by_kind'].get('posting', 0)} / {k['postings_found']} / "
                     f"{k['postings_matching']} | {r['seconds']} | {r['requests']} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where raw data and reports go (outside the repo)")
    ap.add_argument("--only", action="append", help="run only these query ids (repeatable)")
    ap.add_argument("--model", default=llm_mod.DEFAULT_MODEL, help="Ollama model for proposals and classification")
    ap.add_argument("--no-llm", action="store_true", help="no model: catalog and search proposals only")
    ap.add_argument("--no-search", action="store_true", help="no web search (and so no click path)")
    ap.add_argument("--clicks-only", action="store_true", help="only the search-and-click path (no employers)")
    ap.add_argument("--search-interval", type=float, default=20.0, help="seconds between two search queries")
    ap.add_argument("--raw-dir", type=Path, action="append", default=[],
                    help="archived catalog payloads (<kind>_<slug>.json.gz) to read offline; repeatable")
    ap.add_argument("--max-companies", type=int, default=Limits.max_companies)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    out_dir = args.out.expanduser() / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir.mkdir(parents=True, exist_ok=True)
    llm_calls: list = []
    llm = None if args.no_llm else llm_mod.ollama(args.model, calls=llm_calls)
    cat = catalog.load(raw_dirs=args.raw_dir)
    log.info("catalog: %d boards, %d companies, %d archived postings", len(cat.boards), len(cat.companies),
             len(cat.postings))
    web, lim = Web(), Limits(max_companies=args.max_companies)
    web.host_intervals[search.ENGINE_HOST] = args.search_interval
    searcher = cached_searcher(web, args.out.expanduser() / "search_cache.json")
    if args.no_search:  # an ablation: model + catalog proposals only, no click path
        searcher = lambda _query, _limit: []  # noqa: E731
    queries = [q for q in DEFAULT_QUERIES if not args.only or q.id in args.only]
    pre: dict[str, tuple[float, int]] = {}  # query id -> (seconds, requests) of its role searches
    for q in queries if not args.no_search else []:  # role searches first, while the engine still answers
        t0, n0 = time.monotonic(), web.total
        for city in q.cities:
            for template in SEARCH_TEMPLATES:
                searcher(template.format(role=q.role, city=city), 10)
        pre[q.id] = (time.monotonic() - t0, web.total - n0)
    reports = []
    for q in queries:
        calls_before = len(llm_calls)
        report = run_query(q, web, llm, cat, lim, out_dir, searcher, companies_step=not args.clicks_only)
        seconds, requests = pre.get(q.id, (0.0, 0))  # its role searches, made before the query started
        report["seconds"] = round(report["seconds"] + seconds, 1)
        report["requests"] += requests
        report["llm_calls"] = len(llm_calls) - calls_before
        report["llm_seconds"] = round(sum(c["seconds"] for c in llm_calls[calls_before:]), 1)
        (out_dir / q.id / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        reports.append(report)
        log.info("[%s] done: %s", q.id, json.dumps({k: report[k] for k in ("postings_found", "postings_matching",
                                                                            "seconds", "requests")}))
    summary = {"model": None if args.no_llm else args.model, "queries": reports, "refused": dict(web.refused),
               "refused_by_host": dict(web.refused_hosts.most_common()),
               "blocked_hosts": sorted(web.blocked), "requests_total": web.total}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(markdown(reports) + "\n", encoding="utf-8")
    print(markdown(reports))
    print(f"\nrefused: {dict(web.refused)}; blocked hosts: {sorted(web.blocked)}; output: {out_dir}")


if __name__ == "__main__":
    main()
