# Known issues (predicted) and how to avoid them

Written before the team started, from how this skeleton is built. Fix this list as reality differs.

## Setup and platforms

| Problem | Why | Avoid / fix |
|---|---|---|
| `python` not found or opens the Store (Windows) | App execution alias | Install from winget/python.org, disable the alias, use `python` not `python3` |
| `.venv\Scripts\activate` blocked (Windows) | PowerShell execution policy | You don't need to activate: `python scripts/dev.py ...` uses `.venv` itself. Or `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `npm` not found from `dev.py` (Windows) | npm is `npm.cmd` | `dev.py` already looks for `npm.cmd`; open a new terminal after installing Node |
| CRLF breaks `infra/api-entrypoint.sh` in Docker on Windows ("no such file or directory") | Git converts LF to CRLF | `.gitattributes` forces LF for `*.sh`; if it still happens: `git config core.autocrlf input` and re-clone |
| Port 80/443 in use (IIS, Skype, another proxy) | Caddy binds them | Set `HTTP_PORT=8080` in `.env`, open http://localhost:8080 |
| Port 5432 in use | a local PostgreSQL | stop it, or change the port mapping in `infra/docker-compose.yml` |
| Docker on Apple Silicon / Oracle ARM | arm64 | All images are multi-arch; CI builds arm64 on main (not verified on Day 0: no QEMU locally). Don't add packages without arm64 wheels |
| Running the tests against the app's Postgres wipes it | tests drop/recreate every table, including `alembic_version` | `tests/conftest.py` refuses a database whose name doesn't end in `_test` and creates `calibrada_test` on the same server |

## SQLite vs PostgreSQL

| Difference | Consequence | Rule |
|---|---|---|
| SQLite drops timezones | naive datetimes compared with aware ones crash | always use `UTCDateTime` columns and `datetime.now(UTC)` |
| JSON/`Vector384` | JSON list on SQLite, `vector(384)` on Postgres | never query embeddings with raw SQL outside `ai/rag.py:vector_search` |
| pgvector operators | `.cosine_distance()` is not available through the TypeDecorator | use `.op("<=>")` as in `ai/rag.py` (this bit us once) |
| Write locking | SQLite allows one writer; a second session waits then fails "database is locked" | pass the request's `session` down (e.g. `complete_json(..., session=session)`); don't open extra sessions in a request |
| Case-sensitive `LIKE`, `ILIKE` | differs between engines | use `func.lower()` comparisons |
| Migrations | SQLite can't `ALTER COLUMN` | Alembic runs in batch mode on SQLite; always test `alembic upgrade head` on both (CI does) |
| A test passes on SQLite only | different SQL semantics | run `TEST_DATABASE_URL=postgresql+psycopg://calibrada:calibrada@localhost:5432/calibrada_test pytest` before a DB PR (a separate `_test` database, created automatically; the tests wipe it) |

## Models and providers

| Problem | Avoid / fix |
|---|---|
| Qwen3 writes `<think>...</think>` before the JSON | `ai.llm.strip_think` removes it and Ollama gets `/no_think`; never parse raw provider text yourself, use `complete_json` |
| Small models (0.6b-4b) return invalid or partial JSON, invent fields, or answer in prose | one automatic retry with the error, then `LLMError` (see `llm_calls.error`). Keep schemas small, examples short, and test with `python -m evals.run --suite extraction` |
| Small models call tools with wrong arg names or answer without a tool | `run_tool` drops unknown args; the agent eval shows tool accuracy. Prefer qwen3:4b+ for the agent |
| CPU-only Ollama is slow (Day 0, qwen3:4b on CPU: agent steps took 72 s and 240 s; cv_extract on a full CV hit the 300 s timeout) | raise `LLM_TIMEOUT_S`, use qwen3:1.7b, or get the GPU working; use a hosted free tier for demos; responses are cached by input hash in `var/llm_cache` |
| fastembed downloads ~130 MB on first use; fails offline | download once with network; the Docker image downloads at build time when `EMBED_PROVIDER=fastembed` |
| Mixing embeddings from two embedders | similarity becomes meaningless | after switching `EMBED_PROVIDER`, reset the DB and re-seed |
| bge-small scores short queries lower than passages | BAAI recommends the query prefix "Represent this sentence for searching relevant passages: "; not applied yet in `ai/embeddings.py` (measured on Day 0: relevant hits ~0.63-0.67, unrelated ~0.45-0.56 without it) |
| Ollama ignores the GPU (`ollama ps` shows `size_vram 0`) | CPU-only inference is ~10x slower and requests queue behind each other; check the NVIDIA driver/CUDA build of Ollama, or use a hosted provider for evals |
| `RAG_MIN_SCORE` differs per embedder | fake ~0.15, bge-small ~0.6; calibrate with the retrieval suite and the no-match questions |
| Rate limits (429) on free API tiers | the eval runs many calls; run suites one at a time, keep the cache, use `JUDGE_PROVIDER` for a cheaper judge |
| Public job boards change or disappear | check tokens with `python -m ingest.pipeline --check greenhouse:<token>`; a failed fetch is recorded and never marks postings gone |

## Auth, CORS, browsers

| Problem | Avoid / fix |
|---|---|
| Google "origin_mismatch" | add the exact origin (`http://localhost:5173`, `http://localhost`, `https://<ip>.sslip.io`) to the OAuth client |
| Google button missing | `GOOGLE_CLIENT_ID` empty, or the API was not restarted after editing `.env` |
| CORS errors in dev | use the Vite proxy (relative `/v1` URLs) instead of calling `http://localhost:8000` directly; through Caddy there is no CORS at all |
| Token expired after 12 h | `JWT_EXPIRE_MINUTES`; the client logs out on 401 |
| `/v1/admin/*` is open to any signed-in user | set `ADMIN_EMAILS` on the server |

## Team workflow: merge-conflict hotspots

| File | Why it conflicts | How to avoid |
|---|---|---|
| `backend/app/models.py` | everyone adds columns | only Carlos merges model changes; one Alembic revision per PR; rebase and re-run `alembic revision --autogenerate` if two revisions share a parent (`alembic heads` must show one) |
| `backend/alembic/versions/` | two heads | check `alembic heads` in CI before merging (TODO) |
| `backend/app/schemas.py` | many endpoints | add new classes at the end of the matching section; never rename fields (additive changes only) |
| `backend/app/main.py` | router registration | one entry per line in the alphabetical `ROUTERS` list; nothing else changes there |
| `frontend/src/api/types.ts` / `client.ts` | mirrors the backend | regenerate with `npm run gen:api`; keep one function per endpoint |
| `data/fixtures/*` | regenerated by a script | edit `data/synthetic/generate_fixtures.py`, re-run it, commit both |
| `evals/history/runs.jsonl` | appended by everyone | append-only; on conflict keep both sides' lines |
| `.env.example`, `docs/CONTRACTS.md` | shared | same PR as the code change, small diffs |

## Product/logic caveats already known

- With `agent_system.v1` (pin `PROMPT_PINS=agent_system=1`) the fake provider still misses q06 "What
  does the CAD Technician job pay?" and q18 "What do I need to study to be ready for mechanical
  engineering jobs?" (both go to `search_jobs`); v2 and v3 (the default) route both. The fake provider's v2
  rules are keyword lists written from the same prompt, so v2's 18/18 shows the rules are consistent,
  not that a real model will follow the prompt: rerun the agent suite with a real provider before
  claiming it. See `prompts/CHANGELOG.md`.
- q13 still cites the Full-Stack Developer intro sentence instead of its React requirement: the quote
  comes from `ai.rag.best_sentence`, which scores the intro highest because it repeats the job title.
- `skill_gaps` now quotes the posting line that names each gap skill (fixed 2026-12-06; rag_quality
  faithfulness 0.713 on main, 0.797 v1 / 0.818 v2 after). It finds the line with the skill taxonomy, so
  a gap spelled in a way the taxonomy doesn't know gets an empty quote rather than a wrong one.
- The remaining unsupported claims in rag_quality (q03, q04, q15, q16) come from the fixed wording of
  `explain_match` and `search_jobs` answers in the fake provider ("You have 3 of 3 must-have skills",
  "(strong, fit 0.97)"), not from the sources being wrong.
- Agent safety limits, fixed by `agent_system.v3` (2026-12-06; tests in
  `tests/unit/test_agent_system_v3.py`):
  - v3 describes the `<tool_result tool="NAME">` tags the agent really sends. v1 and v2 (kept unchanged
    for comparison) still also name `<posting_data>` tags, which are never sent.
  - Step exhaustion: with v3, a run that uses all 4 tool calls without a final answer answers from the
    collected sources (titles and quotes only, low confidence) instead of the no-match sentence. Pinned
    v1 or v2 runs still give the no-match sentence, on purpose, so their baselines reproduce.
  - Write guard: a proposal is kept only when the question has a write word, names the proposed status
    and names the proposed job. Still open: it is word matching. A question that names a job and a
    status in passing ("Did I mark the CAD Technician job as applied?") still lets an injected proposal
    through, and a job is "named" by any one word of its title or company. The proposal still needs the
    user's Approve, so nothing is written without them.
  - The fake provider never runs out of steps, so the eval suites do not exercise the fallback; only
    the scripted-model unit tests do. A real-model run is needed to see how often it happens.
- The agent suite's p95_ms with fake providers is set by one-time warm-ups (first rescoring, first
  taxonomy scan), so it moves by 10 to 20 ms between runs and between prompt versions; don't read a
  v1/v2 latency difference from it.
- Fixture descriptions are template-generated, so fake extraction scores 1.0 on them. Real postings
  will be much harder; add real (public-board) postings to the extraction set.
- Extraction v1 to v3 (2026-12-06): the fake provider's extraction rules were written from the v2/v3
  prompts, and the 2 inline postings and 3 new CVs in `evals/datasets/extraction.yaml` were written by
  the same agent, so v3's 1.000 (postings) and 0.995 (CVs) only show the rules and prompts agree. A
  real-model run of all three pins is pending, and those labels (plus the Ana/Ben CV labels) are
  model-drafted and need a human review. See `prompts/CHANGELOG.md`.
- Requirements are cached by content hash with no prompt version attached: a posting extracted with
  `job_extract.v1` keeps those requirements after v3 becomes the default. Re-extract (clear
  `postings.requirements`) after changing the prompt if you want old postings to use the new one.
- Only ingest reuses requirements by content hash (`ingest.pipeline.ensure_requirements`). A pasted
  job ("Check a job", `backend.app.services.jobs.analyze_private`) always calls the extractor; with a
  real provider the LLM response cache still answers a repeated paste without a model call.
- Fixed 2026-12-06: a posting whose requirements had been cleared stores a JSON `null`, which
  `IS NOT NULL` does not exclude, so the content-hash lookup could pick that empty row and extract the
  same content again. The lookup now skips the posting itself and empty values (test:
  `test_same_content_hash_never_calls_the_llm_twice`).
- CV skill levels are now usually null (v2+ only fills a level the CV states). Since
  fix/ml-scoring-realism a null level counts fully (1.0) in must-have coverage and only a stated basic level
  is discounted. Counting a null level 0.5 was tried first: on 158 real postings rated by a user it tied every
  fully covered posting with the neutral 0.5 of a posting with no known skills, and Spearman fell 0.21 -> 0.05.
  So a plain keyword list still counts as held; a real extractor that reads levels is what discounts it.
- Scoring realism (fix/ml-scoring-realism, 2026-12-06), from a real user's 175 postings vs their own
  ratings (Spearman 0.16, 35 "strong" rated <= 2/5, mostly mid/senior titles for an intern-level CV).
  Still open:
  - Seniority is read from the title with word lists (`ml/gates.py`). Since fix/extraction-and-seniority-gaps
    "Lead" counts only as a role word, "Manager" only with a technical team word and no customer-facing
    word, and "Level 3"/"L3" (senior) and "Level 2"/"L2" (mid) are read. Still word lists: a title they
    don't know ("Project Manager", "Office Manager", "Lead Hand") gets no seniority, and "L2 Support" is a
    support tier read as mid.
  - Soft skills are an explicit list (`ml/scorers.py:SOFT_SKILLS`), not the whole taxonomy category `general`,
    which also holds real requirements (project management, customer service, documentation) that stay scored.
    Lili may prefer a `soft` taxonomy category instead of the list.
  - The fixture labels can't show the fix: Ana and Ben both have a years fact, no fixture posting has a
    mid/senior title without years or is older than 30 days and active. Matching metrics moved only from
    level weighting (see the PR). The 175-posting comparison stays outside the repo (personal data).
  - `cv_extract.v4` (fix/extraction-and-seniority-gaps) asks for overall years from the Experience date
    ranges, and the fake date-range rule now runs only for v4. Still open: the prompt says "'Present' means
    today", but the CV extraction call sends no date, so a real model has to guess today's year. Passing
    the date in the user message would need a new prompt input.
- The `learned` scorer is trained and evaluated on the same 76 synthetic labels: its metrics are
  optimistic until a held-out, human-labelled split exists.
- Corpus scorers (tfidf, bm25, hybrid_rrf) are relative to the candidate set, so a value is not
  comparable across users or days.
- `rescore_user` recomputes every visible posting when anything changes: fine for hundreds of
  postings, too slow for tens of thousands (Phase 3 workers).
- The first Playwright run raced when two browser projects saved the same job; POST /v1/applications
  now handles the unique-constraint race and the e2e config runs one worker.
- Education gate (fix/gates-education-pursuing, 2026-12-06), from two real ML internship / ML engineer postings
  that showed "Requires a master's degree" while the person rating them marked them "ask". Cause: the fake
  job_extract rules took the HIGHEST degree on a line ("Bachelor's or Master's" -> master) and read a degree
  that only shortens the years ("3+ years, or 2+ with a Master's") as a degree requirement; the gate then
  FAILed any degree gap. Now: the fake rules give the lowest degree on the line and skip "with a <degree>"
  shortcuts (all versions); the gate reads the quoted line, so "currently pursuing / enrolled in" is UNKNOWN
  (student status, not a degree), "preferred / an asset" is PASS, and a required higher degree is PASS with
  "many still consider you" and `EDUCATION_GAP_PENALTY` (0.10) off the weighted fit. FAIL stays only for
  program-only postings ("only open to students of ...") for a non-student, and regulated titles
  (`REGULATED_TITLE`: nurse, lawyer, P.Eng., intern/licensed architect). Still open:
  - The rules are regexes on the quoted line and the title. A regulated role whose title has none of those
    words ("Staff Nurse") gets the penalty instead of the FAIL; a quote that drops "pursuing" loses the
    student reading.
  - A student is detected from words like "expected" or "in progress" on an education fact; the real
    student-status gate in `docs/PLAN.md` (enrolment and graduation facts) replaces this.
  - "Show jobs that ask for a higher degree" is a module default (`ml/gates.py:SHOW_HIGHER_DEGREE_JOBS`),
    not a user setting yet: a real setting needs a `preferences` column (shared contract).
  - 0.10 is a first value; tune it with `python scripts/dev.py agree`. The fixture labels don't move
    (no labelled fixture pair changed gate status), so the matching eval can't show it.
