"""Company discovery (experiment, off by default): reach employers that the job-board catalog does not cover.

Given a role and an area ("psychometrist", Toronto), it:

1. proposes employers that hire for that role there, from three sources: a local open model on Ollama
   (`llm.py`), a free web search (`search.py`, DuckDuckGo's HTML page) and the boards already in the catalog
   (`catalog.py`); then dedupes them (`companies.py`);
2. finds each employer's careers page and applicant-tracking system (ATS): it probes the public Greenhouse,
   Lever, Ashby and SmartRecruiters APIs with slug guesses, and reads the careers page for embedded ATS links
   or schema.org JobPosting JSON-LD (`ats.py`, `pages.py`);
3. reads the postings (the existing ingest adapters where the ATS has one, JSON-LD otherwise), keeps those that
   match the role and the area, and normalises them into the ingest contract (`run.py`);
4. separately, searches the job title plus the city, follows each result link (no LinkedIn, Indeed or
   Glassdoor, no logins) and classifies the page as a posting, a listing or neither: JSON-LD first, the local
   model second (`pages.classify_page`).

5. optionally (`--headless`), pages that need JavaScript are rendered by headless Chromium as a fallback
   (`headless.py`), and Workday and Oracle Recruiting career sites are read through the public job-list endpoint
   their own pages call (`ats.read_workday`, `ats.read_oracle`); a bot check or captcha is recorded and skipped.

Every request goes through `net.Web`: https only, robots.txt obeyed, at most one request per second per host,
the host resolved once and refused if any address is private (the same check as Check a job's link intake),
timeouts, a size cap, a stop on HTTP 429 and on bot checks. No paid API is called. Nothing here is imported by the app;
it runs from the command line only (`python -m ingest.discovery.run`) and writes its raw data outside the repo.
"""
