# Known issues and how to avoid them

Started on Day 0 as a list of predicted problems; since then every entry comes from something we hit or
measured. An item is removed once it is fixed **and** the fix is written down elsewhere (the PR, `prompts/CHANGELOG.md`,
`docs/CONTRACTS.md` or a test); open caveats stay here. Last checked against `main` after #44 (2026-12-06); UI/UX loop notes added 2026-12-07; backend/infra items rechecked on fix/backend-known-issues (2026-12-07); numbers and status words cross-checked with the README, the final report and `docs/EXPERIMENTS.md` on `main` after #144 (2026-12-08).

## Setup and platforms

| Problem                                                                                    | Why                                                            | Avoid / fix                                                                                                                                 |
| ------------------------------------------------------------------------------------------ | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `python` not found or opens the Store (Windows)                                          | App execution alias                                            | Install from winget/python.org, disable the alias, use `python` not `python3`                                                           |
| `.venv\Scripts\activate` blocked (Windows)                                               | PowerShell execution policy                                    | You don't need to activate: `python scripts/dev.py ...` uses `.venv` itself. Or `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `npm` not found from `dev.py` (Windows)                                                | npm is `npm.cmd`                                             | `dev.py` already looks for `npm.cmd`; open a new terminal after installing Node                                                         |
| CRLF breaks `infra/api-entrypoint.sh` in Docker on Windows ("no such file or directory") | Git converts LF to CRLF                                        | `.gitattributes` forces LF for `*.sh`; if it still happens: `git config core.autocrlf input` and re-clone                             |
| Port 80/443 in use (IIS, Skype, another proxy)                                             | Caddy binds them                                               | Set `HTTP_PORT=8080` in `.env`, open http://localhost:8080                                                                              |
| Port 5432 in use                                                                           | a local PostgreSQL                                             | stop it, or change the port mapping in `infra/docker-compose.yml`                                                                         |
| Docker on Apple Silicon / Oracle ARM                                                       | arm64                                                          | All images are multi-arch; CI builds arm64 on main (not verified on Day 0: no QEMU locally). Don't add packages without arm64 wheels        |
| Running the tests against the app's Postgres wipes it                                      | tests drop/recreate every table, including `alembic_version` | `tests/conftest.py` refuses a database whose name doesn't end in `_test` and creates `calibrada_test` on the same server              |

## SQLite vs PostgreSQL

| Difference                                                   | Consequence                                                                                                                                                                       | Rule                                                                                                                                                                                             |
| ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| SQLite drops timezones                                       | naive datetimes compared with aware ones crash                                                                                                                                    | always use `UTCDateTime` columns and `datetime.now(UTC)`                                                                                                                                     |
| JSON/`EmbeddingVector`                                     | JSON list on SQLite, size-free `vector` on Postgres (size in `embed_dim`)                                                                                                     | never query embeddings with raw SQL outside `ai/rag.py:vector_search`                                                                                                                          |
| pgvector operators                                           | `.cosine_distance()` is not available through the TypeDecorator                                                                                                                 | use `.op("<=>")` as in `ai/rag.py` (this bit us once)                                                                                                                                        |
| Write locking                                                | SQLite allows one writer; a second session waits then fails "database is locked"                                                                                                  | pass the request's `session` down (e.g. `complete_json(..., session=session)`); don't open extra sessions in a request                                                                       |
| Case-sensitive `LIKE`, `ILIKE`                           | differs between engines                                                                                                                                                           | use `func.lower()` comparisons                                                                                                                                                                 |
| Migrations                                                   | SQLite can't `ALTER COLUMN`                                                                                                                                                     | Alembic runs in batch mode on SQLite; always test `alembic upgrade head` on both (CI did until it was paused on Dec 7; run it by hand now)                                                     |
| No approximate-nearest-neighbour index on the vector columns | pgvector answers `ORDER BY embedding <=> q` with an exact scan; at ~40 chunks (fixtures) to a few thousand that is milliseconds, and exact results keep the evals deterministic | add an HNSW index (`vector_cosine_ops`) in a migration only when the chunk count makes the scan slow, and include the before/after eval table: approximate search can change rankings          |
| Laptop runs never exercised Postgres                         | SQLite is the default `.env`                                                                                                                                                    | `python scripts/dev.py up-pg` starts, migrates and seeds the compose Postgres + pgvector; see README "Run the production stack locally"                                                        |
| Postgres refuses what SQLite stores                          | a NUL (0x00) in text and an id past 2^31 raise `DataError` on Postgres; SQLite stores the NUL and raises `OverflowError` only past 2^63, so a laptop never saw the 500        | both are a 422 `invalid_value` (`errors.py`); pasted jobs drop NUL before storing (`analyze_private`); test: `tests/integration/test_input_hardening.py`                                 |
| A test passes on SQLite only                                 | different SQL semantics                                                                                                                                                           | run `TEST_DATABASE_URL=postgresql+psycopg://calibrada:calibrada@localhost:5432/calibrada_test pytest` before a DB PR (a separate `_test` database, created automatically; the tests wipe it) |

## Models and providers

| Problem                                                                                                                                                           | Avoid / fix                                                                                                                                                                                                          |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Qwen3 writes `<think>...</think>` before the JSON                                                                                                               | `ai.llm.strip_think` removes it and Ollama gets `/no_think`; never parse raw provider text yourself, use `complete_json`                                                                                       |
| Small models (0.6b-4b) return invalid or partial JSON, invent fields, or answer in prose                                                                          | one automatic retry with the error, then `LLMError` (see `llm_calls.error`). Keep schemas small, examples short, and test with `python -m evals.run --suite extraction`                                        |
| Small models call tools with wrong arg names or answer without a tool                                                                                             | `run_tool` drops unknown args; the agent eval shows tool accuracy. Prefer qwen3:4b+ for the agent                                                                                                                  |
| CPU-only Ollama is slow (Day 0, qwen3:4b on CPU: agent steps took 72 s and 240 s; cv_extract on a full CV hit the 300 s timeout)                                  | raise `LLM_TIMEOUT_S`, use qwen3:1.7b, or get the GPU working; use a hosted free tier for demos; responses are cached by input hash in `var/llm_cache`                                                           |
| fastembed downloads ~130 MB on first use; fails offline                                                                                                           | download once with network; the Docker image downloads at build time when `EMBED_PROVIDER=fastembed`                                                                                                               |
| Mixing embeddings from two embedders                                                                                                                              | similarity becomes meaningless                                                                                                                                                                                       |
| bge-small scores short queries lower than passages                                                                                                                | BAAI recommends the query prefix "Represent this sentence for searching relevant passages: "; not applied yet in `ai/embeddings.py` (measured on Day 0: relevant hits ~0.63-0.67, unrelated ~0.45-0.56 without it) |
| Ollama ignores the GPU (`ollama ps` shows `size_vram 0`)                                                                                                      | CPU-only inference is ~10x slower and requests queue behind each other; check the NVIDIA driver/CUDA build of Ollama, or use a hosted provider for evals                                                             |
| `RAG_MIN_SCORE` differs per embedder                                                                                                                            | fake ~0.15, bge-small ~0.6; calibrate with the retrieval suite and the no-match questions                                                                                                                            |
| Rate limits (429) on free API tiers                                                                                                                               | the eval runs many calls; run suites one at a time, keep the cache, use `JUDGE_PROVIDER` for a cheaper judge                                                                                                       |
| Public job boards change or disappear                                                                                                                             | check tokens with `python -m ingest.pipeline --check greenhouse:<token>` (also `lever:`, `ashby:`, `smartrecruiters:`); a failed fetch is recorded and never marks postings gone                             |
| Lever's API sometimes times out or refuses connections for a few minutes (2026-12-06: a 10 s ReadTimeout on one board, then ConnectError on 57 requests in a row) | the board's run is marked failed and nothing is marked gone; the next day's run, or `--check lever:<company>`, tries again                                                                                         |
| Workable's public widget API answers 429 after about 70 requests even at 1 request/second                                                                         | no Workable adapter (it also had few Canadian postings); see the notes at the top of `ingest/canada_boards.yaml`                                                                                                   |
| SmartRecruiters needs one request per posting (the list has no description)                                                                                       | Accor alone has ~260 Canadian postings, about 4-5 minutes at 1 request/second; `max_postings` caps a board in the config                                                                                           |

### Two model paths that do not follow LLM_PROVIDER (deliberate)

Product LLM calls (CV and job extraction, the assistant, and the re-rank judge) use
`ai/llm.py` and `get_provider()`. Two additional model paths use independent
provider configurations:

- **PII redaction second pass** (`ai/redact.py`, `REDACT_SECOND_PASS=llm`,
  `REDACT_LLM_*`): runs after the rule-based redaction pass. Local development
  uses Ollama, while production supports Amazon Bedrock (Nova Lite,
  `ca-central-1`) through `REDACT_LLM_PROVIDER`. If the configured provider fails
  or times out, the system retains the rules-only result without attempting
  another provider. See PR #171.
- **Company discovery** (`ingest/discovery/`, CLI-only experiment, default
  `qwen2.5:7b`): offline tooling, not part of the app's request path.

Also: `get_provider()` is cached, so a provider change in `.env` needs an API restart.

## Auth, CORS, browsers

| Problem                                                                                       | Avoid / fix                                                                                                                                                                                                                                                                                                                                                                   |
| --------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Google "origin_mismatch"                                                                      | add the exact origin (`http://localhost:5173`, `http://localhost`, `http://localhost:8765` for the deck demo, `https://<ip>.sslip.io`) to the OAuth client                                                                                                                                                                                                            |
| Google button missing                                                                         | `GOOGLE_CLIENT_ID` empty, or the API was not restarted after editing `.env`                                                                                                                                                                                                                                                                                               |
| CORS errors in dev                                                                            | use the Vite proxy (relative `/v1` URLs) instead of calling `http://localhost:8000` directly; through Caddy there is no CORS at all                                                                                                                                                                                                                                       |
| Token expired after 12 h                                                                      | `JWT_EXPIRE_MINUTES`; the client logs out on 401                                                                                                                                                                                                                                                                                                                            |
| API stops at start with "JWT_SECRET is the example placeholder or shorter than 32 characters" | `APP_ENV` is not `dev`/`test` (a server), or `APP_ENV=dev` with uvicorn listening beyond localhost (`--host 0.0.0.0`, e.g. `docker compose up`, which publishes ports 80/443): set `JWT_SECRET` to the output of `openssl rand -hex 32` in `.env`. On a laptop keep `APP_ENV=dev` and the default host; the API then logs a warning about the placeholder |
| No "Continue as Ana (demo)" button                                                            | `DEMO_LOGIN` defaults to false since fix/backend-known-issues: set `DEMO_LOGIN=true` in `.env` (`.env.example` and `python scripts/dev.py api` do) and restart the API                                                                                                                                                                                              |
| Login form greyed out ("Email sign-in is off on this server")                                 | `PASSWORD_LOGIN` is false (the server default). `python scripts/dev.py api` turns it on                                                                                                                                                                                                                                                                                   |
| Email sign-up does not check the address                                                      | not built: no email verification or password reset yet. Keep `PASSWORD_LOGIN` off on public servers, or set `ALLOWED_EMAILS`. A later Google sign-in for the same email removes the password                                                                                                                                                                              |
| Failed-login limit forgets after a restart                                                    | the counters (10 failures per email + client address, 50 per address, in 15 min) live in process memory, like the LLM limits                                                                                                                                                                                                                                                  |
| Many addresses guessing one account are not slowed down together                              | the lockout is per email + address since fix/backend-review-followups, so a stranger can no longer lock the owner out, but a botnet gets 10 guesses per address. Passwords are at least 10 characters; keep `PASSWORD_LOGIN` off on public servers until there is a shared store and email verification                                                                     |
| "New user (demo)" accounts pile up                                                            | each click creates one; guests older than 24 h are deleted on the next click. The deck demo (`docs/slides/demo/serve.py` on the `docs/slides-deck` branch) also resets its database                                                                                                                                                                                       |
| Two first votes on one item at the same instant can still make two feedback rows              | `POST /v1/feedback` keeps one row per user + item by reading first (fix/backend-review-followups), which handles a double click; there is no unique index yet (a migration would have to remove older duplicates first). Add `UNIQUE(user_id, target_type, target_id)` with the next feedback migration                                                                   |
| `/v1/admin/*` is open to any signed-in user                                                 | only with `DEV_MODE=true` (local dev); otherwise it answers 404 except to `ADMIN_EMAILS`. Set `ADMIN_EMAILS` on any shared dev server                                                                                                                                                                                                                                   |
| The Lab link or "How it was scored" is missing                                                | the API runs without `DEV_MODE` (the deployed default). `python scripts/dev.py api` turns it on; restart the API after editing `.env`                                                                                                                                                                                                                                   |
| Rate limits reset on restart, and each process counts alone                                   | `LLM_RATE_LIMIT_*` counters live in memory (`backend/app/ratelimit.py`); fine for one container, and Render's sleep resets them. The LLM key's own spend limit is the real cap; Phase 3 moves the counters to a shared store                                                                                                                                              |

## Team workflow: merge-conflict hotspots

| File                                          | Why it conflicts        | How to avoid                                                                                                                                                                           |
| --------------------------------------------- | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `backend/app/models.py`                     | everyone adds columns   | only Carlos merges model changes; one Alembic revision per PR; rebase and re-run `alembic revision --autogenerate` if two revisions share a parent (`alembic heads` must show one) |
| `backend/alembic/versions/`                 | two heads               | `alembic heads` must show one; CI's `alembic upgrade head` fails when there are two, so merge `main` and re-parent your revision                                                 |
| `backend/app/schemas.py`                    | many endpoints          | add new classes at the end of the matching section; never rename fields (additive changes only)                                                                                        |
| `backend/app/main.py`                       | router registration     | one entry per line in the alphabetical `ROUTERS` list; nothing else changes there                                                                                                    |
| `frontend/src/api/types.ts` / `client.ts` | mirrors the backend     | regenerate with `npm run gen:api`; keep one function per endpoint                                                                                                                    |
| `data/fixtures/*`                           | regenerated by a script | edit `data/synthetic/generate_fixtures.py`, re-run it, commit both                                                                                                                   |
| `evals/history/runs.jsonl`                  | appended by everyone    | append-only; on conflict keep both sides' lines                                                                                                                                        |
| `.env.example`, `docs/CONTRACTS.md`       | shared                  | same PR as the code change, small diffs                                                                                                                                                |

## Found with real models (Claude Haiku and Sonnet, 2026-12-06)

Numbers and set-up: `docs/EXPERIMENTS.md`, X12 and "Human agreement".

- **Answers mention postings they don't cite.** The first runs said only 34-36% of claims were backed; that was
  the judge seeing only a title and a quote per source (fixed in fix/ai-real-model-findings: Haiku faithfulness
  0.852, groundedness 0.667; Sonnet judging the same answers 0.829 / 0.500). What stays unsupported is claims
  about postings the agent read but did not cite, and hedges ("the full posting may state pay"). Owner: Brayan
  (#47). `agent_system.v4` ("cite every posting you mention") measured on Haiku with a Sonnet judge, two samples
  (feat/ai-agent-approve-guard): groundedness 0.917 both, unsupported claims 0.028 / 0.085. What is left:
  claims about the whole result list ("exactly two remote jobs fit", "no other posting mentions Power BI").
- **Judge model.** The default judge is still the generator. `JUDGE_MODEL=<model>` alone now grades with another
  model on the same provider; quote rag_quality numbers with the judge named (the variant shows it).
- **Strong was too generous on skills (fixed in feat/ml-strong-calibration, measured, not proven on people).**
  Cause: the fit averages only the sections it knows, so a posting that lists no hard skills (or only soft ones)
  dropped the 40% skills weight and reached 0.90 on location, experience, degree and pay; the must-have floor was
  skipped for it. That is the "Junior Data Analyst shown Strong to a mechanical engineer" walkthrough bug, and 4 of
  the 8 strong labels on the 173-posting real run. Fix: strong needs skill evidence (must-haves, else
  nice-to-haves, at 70% or more; no listed skills = possible at most). Strong on that run 8 -> 3. What is still open:
  - Most label sets are script- or AI-made (rubric script, silver AI-labelled, cross-domain weak labels; the
    tracker's 1-5 scores are its own formula). The one person-made set is the team's 400 pairs on synthetic
    profiles (#145, `data/labels/labels_human.csv`): on its posting-disjoint TEST half the current thresholds give
    Strong precision 0.875 and recall 0.636 (151 active pairs), and thresholds tuned on DEV did not beat them
    (`ml/reports/matching_report.md`). The 173-posting real run is still measured against AI labels only.
  - The grid search ties: thresholds 0.65-0.80, section minimums and most weight sets give the same labels on these
    sets, so they cannot choose among them. Kept the current numbers.
  - A cross-domain job that happens to list one must-have the user holds (e.g. only "Excel") can still be strong; a
    title-family cap was measured (it removes one more strong on the real run) but not applied.
  - On the diverse cross-profession set (510 postings x 10 personas, qwen3:4b extraction) cross-group false strong
    went 13 -> 1 of 3,458. Same-group recall went 2.8% -> 12.0% with phrase must-haves, which is still low:
    AutoCV finds few matches for nurses, physicians, teachers and the other new groups. Phrase matching is word
    overlap (no synonyms, no embeddings); `missing_skills` still lists a phrase the coverage counted as held.
  - Stored matches are recomputed through `LABEL_RULES_VERSION` in the profile hash; a run DB scored before this
    branch still shows the old labels until it is rescored.
- **Real-model latency.** Agent p95 for the 18 questions is 9.7 s on Haiku and 8.6 s on Sonnet in the Dec 6 re-run
  (cold cache; the first X12 run read 7.1 s and 10.6 s; fake: about 50 ms).
  The UI's loading state has to cover that; the response cache only helps on repeated questions.
- **The prompt versions still matter on a real model:** Haiku's agent answer accuracy is 0.778 (v1), 0.833 (v2),
  0.889 (v3), measured with the old skill-gap checks. The failures that were left on v3 (q07, q17, q18) were the
  eval demanding the fake's wording "skill gaps", not wrong answers: with the content check of
  fix/ai-real-model-findings the same answers score 1.000, and a fresh run 0.944 (q14 missed "Full-Stack
  Developer" once). Those per-version numbers were not re-measured with the new check.
- **qwen3:8b on the lead's GPU timed out** on 175 real postings because Qwen3's reasoning was on (`/no_think` does
  not stop it on Ollama 0.16). Fixed by `LLM_THINK=false` (the default): about 15 s per real posting on qwen3:8b,
  8 s on qwen3:4b (EXPERIMENTS.md, "X12 local models"). Still open: no `num_predict` cap, so a rare repetition loop
  runs to the timeout, and about 1 real posting in 10 (qwen3:4b) fails the `job_extract` schema.

## Few matches for a real profile (fix/ml-no-match-causes, 2026-12-07)

A real CV against 462 live postings got 0 strong and 44 possible (fix: 1 / 58), and on the 173 postings a careful
reader labelled, 23 of 37 "yes" were hidden (fix: 18 to 19, depending on the extraction). Fixed on that branch:
unknown work mode with no mode preference, right-to-work boilerplate, remote limited to the user's province,
PL/SQL, "X or Y" must-haves, the missing-skill list disagreeing with coverage, machine learning implied by its
frameworks, "M.S."/"B.S.", a graduate certificate stored as "master". Still open:

- **Generic must-haves match no CV fact.** *Partly fixed by job_extract v4 (feat/ml-extract-v4): data structures,
  algorithms, OOP and SDLC are left out when the posting asks for a computing degree or 2+ years (on 460 real
  postings: 36 -> 4 such must-haves). Still open when a posting asks for neither, and for "backend development"-style
  phrases.* Original note: "Algorithms", "data structures", "object-oriented design", "software
  development lifecycle", "backend development" are not written on a CV as skills, so a developer with a degree
  and years of work covers 0 of them (Amazon SDE early career: 1 of 5). Most of the remaining hidden "yes"
  postings. Next: let cv_extract list the fundamentals a degree or a developer job shows, or a small implied-skill
  rule per degree field (`ml/taxonomy.py` IMPLIES only covers frameworks today).
- **"Any of these" lists are extracted as "all of these".** *Fixed for new extractions by job_extract v4: postings
  with an "x or y" must-have 7 -> 287 of 460, must-haves per posting 7.2 -> 5.9. Postings stored under v3 keep their
  old requirements until re-extracted (the next ingest does it only when the posting text changes).* Original note: `job_extract` returns each alternative as its own
  must-have (Trench "AI & ML Developer Intern" 17 must-haves, ShyftLabs 16, PointClickCare 20), so coverage
  can't be high. Coverage now treats an "X or Y" item as one requirement, but the extractor rarely writes one.
  Next: a `job_extract` version that keeps an alternatives group as one "a or b or c" item; needs re-extraction.
- **French-only postings.** A posting written entirely in French with no stated language line has no
  `languages_required`, so the language gate passes it for a user with basic French.
- **An UNKNOWN gate raises the "possible" skill floor to half the must-haves** (`ml/score.py` fit_label). An
  internship that "asks for current students" was UNKNOWN for a student whose education quote lost its
  "expected" date; cv_extract v6 keeps the date in the quote, but saved profiles keep the old quote until the
  user re-uploads or edits the fact.
- **A skill with no stated level counts fully, "basic"/"learning" counts half.** With v6 reading a "learning"
  tier as 1, coursework skills now count half where v5 left them unknown (full): on the 173 labels the v6 levels
  moved some possible <-> not both ways (accuracy 0.451 -> 0.416 with the same gates, yes hidden 18 -> 16).
- **Remote "select locations" and remote-in-another-city stay UNKNOWN** ("Remote - Canada: Select locations",
  a remote job listed in a city the user did not choose): we can't tell from the text.
- **Big-company boards are mostly senior.** 137 of the 462 live postings FAIL on stated years (7+ for a CV
  showing 5) and 17 on required French: those blocks are correct; more boards with junior roles is the fix.

## Direction fit (feat/ml-direction-fit, 2026-12-07)

`ml/direction.py` reads only target titles and their level words. Measured limits (numbers in
`docs/EXPERIMENTS.md`, "Direction fit"):

- **A one-word role target still matches loosely within one level.** "AI Intern" no longer matches a staff role
  (a target title that names a level only counts for jobs within one level of it), but it still matches any mid
  title containing "AI", and "Data Science Intern" matches "Measurement Science Manager" by half through
  "science". Next: count how much of the job title the target covers too.
- **Level comes from the title only.** "Data Science, Metrics" (3+ years) has no level word, so it counts as mid;
  stated years are the experience gate's job. A target title with no level word ("Machine Learning Engineer")
  matches any level and adds no target level.
- **Skill-led matches off the target titles drop.** On the 173 reader labels, three "yes" developer roles on the
  seeker's core stack fell from Possible to Not even with the default (skills, w = 0.8): reader-labelled "yes"
  hidden went 19 -> 22 (24 with "Where I want to go") while accuracy and macro-F1 rose slightly.
- **The default keeps some off-target jobs.** With no `fit_focus` (skills), the executive business partner stays
  in that seeker's top 15 (#11); "Where I want to go" removes it but lets two "Measurement Science Manager" roles in.
- **Same-profession jobs with other titles lose a little.** On the cross-profession set, same-group Strong or
  Possible went 79 -> 75 of 642 (cross-group 27 -> 20 of 3458). The committed fixture eval: feed macro-F1
  0.838 -> 0.798 (Ana's Staff Accountant, labelled possible, is now Not).
- **Student status needs a date or a word, and a certificate needs aim_high.** An education fact counts as current
  only if its quote says "expected/in progress/..." or its end date is after today; a profile saved before
  cv_extract v6 has neither until the user adds the date. A graduate-certificate student passes "pursuing a
  Bachelor's or Master's" only with `degree_strictness="aim_high"` (row M8). Graduation windows ("Dec 2027 to Summer
  2028") are not read.
- **UI/UX loop (fix/frontend-ux-loop, 2026-12-07), left open (Low):** (the "already applied" proposal, the
  double result, the native CV input, the reason marks guessed from words and the per-browser tour flag were
  fixed in fix/frontend-ux-leftovers: docs/CONTRACTS.md "UX leftovers")
  - Applications still uses a native `<select>` for the status and a native date input for "Your deadline"
    (the preferences say no OS widgets); a custom picker like the Profile's kind picker is the fix.
  - Check a job keeps its explanatory subtitle ("Paste text or a link, or drop a file. Private to you."): that
    page was being changed on another branch at the same time, so the one-title-per-level pass skipped it.
  - The Radar's fit stays on each card (coloured top edge + "Strong fit"); grouping the list under "Strong
    matches" / "Worth a look" headers was left out because the AI re-rank order can interleave the labels.
    (Since feat/frontend-field-notes-theme the Best-fit list opens with "Today's 3" and then "Also worth a
    look", which split by position and tracking, not by label.)
  - A user signing in from the deck's demo server as a rewritten "new" Ana (as `onboarding.spec.ts` does) shares
    Ana's server flag: the specs answer `POST /v1/preferences/onboarded` themselves so Ana's real flag stays unset.
- **e2e against the slides' demo server:** `radar.spec.ts` "drawer ... dev data" expects a dev-mode API;
  `docs/slides/demo/serve.py` on the `docs/slides-deck` branch runs without `DEV_MODE`, so that one test fails there (it passes against `python scripts/dev.py api`). The two
  Lab specs need eval runs in the database: `python scripts/dev.py db` does **not** add them (checked on a fresh
  database, 2026-12-07: 0 rows, both Lab specs fail); run `python scripts/dev.py eval` once (fake providers, about 15 s); the demo server's
  template database has none, so they fail there too (also with `DEV_MODE=true` on that database). `full-journey.spec.ts` needs a fresh database: a run that
  was killed halfway leaves Ben's CV facts behind and the next upload finds nothing new to review.
- **e2e order (test/e2e-order-independent, 2026-12-08):** the API cannot delete an application, so specs that save
  Ana's jobs used up her untracked Strong/Possible ones, and in a full run the Radar's "Today's 3" and "filters and
  sort live in the URL" tests found Today's 3 empty (4 failures; they passed alone). Those two tests now sign in as
  a fresh guest given Ana's preferences and confirmed facts through the API (`signInAsFreshAna` in
  `radar.spec.ts`). On the dev setup a second full run also failed `full-journey.spec.ts`: Ben's strong matches
  were left "withdrawn", which cannot move to applied; the spec now moves them back to saved first and its
  restore withdraws them again. Two full runs in a row on one fresh database pass.

## AI re-rank (beta, opt-in; feat/ai-rerank-mode, 2026-12-07)

| Problem                                                                                         | Why                                                                                                                                                                                                                                                                                                           | Avoid / fix                                                                                                                                                                                                                                                  |
| ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| First feed load in AI mode is slow (measured 12.2 s for 24 jobs on Claude Haiku 5.5, 6 workers) | one judge call per uncached job, inside the feed request                                                                                                                                                                                                                                                      | reloads read `rerank_cache` (0.09 s, 0 calls); a profile edit re-judges every shown job. Phase 2: judge new postings in the nightly batch instead of in the request                                                                                        |
| Cost grows with users x new postings                                                            | ~2.3k input + ~500 output tokens per job (measured)                                                                                                                                                                                                                                                           | ~$0.0005 per job at the search3 price constants ($0.10 / $0.50 per Mtok): ~$0.012 for 24 jobs, ~$0.025 for a first top 50. The only cap today is `LLM_RATE_LIMIT_*` (one request per feed load with new judgments); a per-user daily dollar cap is Phase 2 |
| It can only re-order what the rules show (default `RERANK_SCOPE=visible`)                     | by design: gates hide, labels stay                                                                                                                                                                                                                                                                            | in the real check the rules showed 24 jobs; AI order took the top 15 from 11 to 13 worth applying, not the 15/15 of the search3 judge, which saw all 462 postings. Letting the judge see on-target "weak" jobs is a Phase 2 product decision                 |
| The judge can put a wrong job first                                                             | it scored "Senior ML Engineer, Fulfillment" (labelled no) 70, top of the list, for a student profile                                                                                                                                                                                                          | the rules label stays on the card next to the AI line, so a disagreement is visible; the prompt is versioned (`rerank_judge.v1`) and changes ship with the eval table                                                                                      |
| Quota counts one request per feed load, not per call                                            | a feed load makes up to `RERANK_TOP_N` calls                                                                                                                                                                                                                                                                | set `LLM_RATE_LIMIT_GLOBAL_PER_DAY` with that in mind; when it is used up the feed falls back to the rules order with a note                                                                                                                               |
| Worker threads log `llm_calls` with their own short sessions                                  | the request's session can't be shared across threads                                                                                                                                                                                                                                                          | on SQLite a busy moment can drop a log row (warning only; the feature is unaffected); the fake provider runs single-threaded                                                                                                                                 |
| Migration id `0004_rank_mode`                                                                 | another branch (UX loop) also adds a `0004` on top of 0003                                                                                                                                                                                                                                                  | whichever merges second sets its `down_revision` to the other's id, so `alembic heads` shows one head                                                                                                                                                    |
| `RERANK_SCOPE=wide` shows jobs labelled weak                                                  | by design: the judge may bring an on-target weak job (e.g. a 2027 ML internship whose student gate is UNKNOWN) into the list                                                                                                                                                                                  | experimental, off by default; in search4 it took the top 15 from 10 to 12 worth applying (n = 15, p = 0.63) for twice the judge calls. The card keeps the weak label and the rules' reasons next to the AI line                                              |
| Local judge on Ollama is far too slow here                                                      | on this laptop the Ollama service fails to initialise CUDA (`ggml_cuda_init: failed to initialize CUDA: unknown error`), so it runs on the CPU: qwen2.5:7b about 103 s per judgment, qwen3:4b about 35 s with 33 of 105 judgments failing (invalid JSON or quote check), llama3.2 3B returned no valid JSON | fixing needs a service or driver restart (sudo). With a working GPU, measure again before offering a local re-rank; the `ollama` provider already exists (`LLM_PROVIDER=ollama`)                                                                         |

## Company discovery (experiment, CLI only; feat/ingest-company-discovery, 2026-12-07)

| Problem                                                                         | Why                                                                                                                                                                                                                             | Avoid / fix                                                                                                                                                                                                                                                                                                                |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The free web search stops after a handful of queries                            | DuckDuckGo's HTML page answered 202 with its bot-check ("anomaly") page after about 5 queries in 2 minutes, and was still blocked more than an hour later; Mojeek, Brave, Bing and Startpage disallow `/search` in robots.txt | discovery stops searching for the run on the first bot check (never tries to get past it), searches at most once every 6 s and caches every answer (`search_cache.json`), so a re-run repeats no query. A nightly job needs a search API with terms that allow it (a paid key, so out of scope here) or no search at all |
| SmartRecruiters' API can't be probed                                            | `api.smartrecruiters.com/robots.txt` disallows everything for `*` (it allows only LinkedInBot)                                                                                                                              | discovery obeys it: SmartRecruiters is never probed. The daily catalog's adapter (`ingest/sources/smartrecruiters.py`) does not read robots.txt; whether a documented public API is covered by robots.txt is a question for the team                                                                                     |
| Workday career sites give nothing                                               | `*.myworkdayjobs.com` answered 429 to a plain request (robots.txt included) and builds its pages with JavaScript                                                                                                              | the host is blocked for the run on the first 429; Workday is only counted as "detected". Banks, hospitals and universities use it a lot, which is most of the gap below                                                                                                                                                    |
| Large public employers' sites are not readable                                  | hospitals, school boards, cities and governments run their own systems, Taleo, Workday or njoyn; some answer 403 to a non-browser (e.g. a city site) or fail TLS (unreachable robots.txt = disallow all, RFC 9309)              | counted as "careers page found" or "ATS detected" with no postings. Without `--headless` only JSON-LD / microdata is read. `--headless` (X22) renders JavaScript-only pages as a fallback; a 403 stays a 403, because the page is still fetched with our own client and agent name                                     |
| Headless Chromium is browser automation, which AGENTS.md lists as a later phase | Alejandro asked for it explicitly for this experiment: open JavaScript sites in a headless Chromium, robots.txt first                                                                                                           | kept opt-in (`--headless`), CLI only and read-only: no clicks on forms, no logins, no applications; the app never imports it; Playwright is an experiment extra and CI uses a fake browser                                                                                                                               |
| Workday stays unreadable, even with `--headless`                              | `*.myworkdayjobs.com` answers 429 to robots.txt itself for our agent name (checked 2026-12-07 on two tenants)                                                                                                                 | unreadable robots.txt = disallow all, so neither fetcher opens it and its job-list endpoint is never called; the host is blocked for the run. Changing the agent name or the browser fingerprint to get through would be evasion, which is out of scope                                                                    |
| A bot check or captcha ends a host's run                                        | Cloudflare, Akamai, Imperva, DataDome and PerimeterX pages, in the plain or rendered answer                                                                                                                                     | recorded per host (`bot_check_hosts` in each report) and skipped; never solved or evaded. Markers are kept narrow: Cloudflare's normal `challenge-platform` script was a false positive and was removed; a page whose reCAPTCHA is only a contact form (1,500+ visible characters) is not a bot check                  |
| A rendered page can need a script from an unlisted host                         | sub-requests are allowed only from the same site or a short CDN list (`headless.CDN_HOSTS`)                                                                                                                                   | a page whose app code lives elsewhere renders empty and gives nothing; add the vendor's own CDN to the list after checking it (Oracle's `static.oracle.com` and Workday's `myworkdaycdn.com` were added this way)                                                                                                      |
| Oracle Recruiting's page renders slowly                                         | the app loads many modules; its job list was not in the DOM after the settle time                                                                                                                                               | Oracle sites are read through the requisition endpoint their page calls, not the rendered page                                                                                                                                                                                                                             |
| A guessed slug can be another company's board                                   | "universityoftoronto" on Greenhouse is an unrelated company's intern board                                                                                                                                                      | a board found by guessing is kept only when its Canadian postings name the employer (`ats.board_is_theirs`); the rejection is recorded in `companies.jsonl`                                                                                                                                                            |
| The model invents or misremembers domains                                       | qwen2.5:7b gave `rbccorp.com` for RBC (it redirected to an unrelated company) and domains that do not resolve                                                                                                                 | a domain that does not resolve falls back to a "<name></name> careers" search; one that lands on an unrelated host (`companies.same_site`) is dropped                                                                                                                                                                    |
| The model proposes mostly the best-known institutions                           | asked for employers of a role, a 7B model lists universities, hospitals, the big banks and the Big Four, which are exactly the sites above                                                                                      | the prompt asks for mid-sized and small employers too; search proposals (when search works) and the catalog add smaller employers                                                                                                                                                                                          |

## Logging (feat/backend-central-logging, 2026-12-07)

Every request and the important steps are logged through `backend/app/observability.py`
(docs/OBSERVABILITY.md). Open gaps:

| Gap                                                                                                                                                                 | Why                                                                | Avoid / fix                                                                                                                                        |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Two processes writing one `app.jsonl` (uvicorn `--workers N`, or the API and `python -m ingest.pipeline` at once) can lose or mix lines when the file rotates | `RotatingFileHandler` is per process                             | One process per `LOG_DIR`, or `LOG_DIR=` (stdout only) and let the container collect stdout                                                    |
| The redaction guard is a list of risky field names plus patterns, not a proof                                                                                       | A new field called e.g. `title_list` holding CV words would pass | Log ids, counts, field names and error types only; reviewers check every new `log_event` field. Tests plant a name/email/phone and grep the file |
| A failed request that never reached the API (network down, CORS) has no trace id                                                                                    | The id is made by the API                                          | The browser console shows it; check the API is running (`/health`)                                                                               |
| The frontend sends no logs of its own                                                                                                                               | Phase 1 scope                                                      | A JavaScript error is only in the browser console                                                                                                  |
| `llm.call` errors from the `cli` provider keep 200 scrubbed characters of the command's stderr                                                                  | That is the only clue when the CLI fails                           | Dev only; a CLI that prints its prompt to stderr would leak part of it: don't use one                                                              |
| Eval, training and discovery CLIs still `print` their reports                                                                                                     | They are command-line tools whose output is the report             | Their failures still reach the log through `logging`                                                                                             |
| No retention or shipping beyond 5 rotated files of 5 MB                                                                                                             | Phase 1 runs on one box                                            | `add_sink` is the place for a hosted log service or an OpenTelemetry exporter (FastAPI's own OTel spans are no-ops: no SDK installed)            |

## "Needs your answer" (fix/frontend-unknowns-answer-flow, 2026-12-07)

Measured on the replayed public catalog (2,046 active postings, fake LLM and embeddings) with four synthetic
CVs: about half the jobs carry at least one unknown, and most of those are questions about the posting, not the user.

| Problem                                                                                                                                                                                              | Why                                                                                                                          | Avoid / fix                                                                                                                                                                                                                       |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| An answer takes 8-20 s on a 2,000-posting catalog before the drawer shows the result                                                                                                                 | the PUT rescores every job of the user (`score_many` over the whole catalog: TF-IDF fit and posting embeddings on the fly) | the drawer says "Saving and updating your matches…" until it is done, and it is paid once (before: 8 s on every drawer open and again on the feed). Making `score_many` incremental or storing posting vectors is the real fix |
| Most unknowns are about the posting: work mode not stated (425 jobs), remote place restrictions (393), no city (150), an equal-opportunity paragraph read as a work-permit rule (138)                | the posting doesn't say, or the extractor took boilerplate                                                                   | the drawer says only the employer can answer these and offers no Profile link; the chips still show on the card                                                                                                                   |
| With the fake LLM, "licences" are whole sentences (export-control and licensing boilerplate) and the CV's "Advanced proficiency in english" gives no language fact, so 52 jobs ask the English level | the fake extractor takes any line with "licence/license" and has no language pattern for that wording                        | a real model extracts short names; the question still answers in one click                                                                                                                                                        |
| A driver's licence class is not compared                                                                                                                                                             | every ordinary driver's licence answers every other (`ml.qualifications.is_drivers_licence`)                               | commercial classes (1-4, AZ, DZ) are matched only word for word; refine if a job needs a class the user lacks                                                                                                                     |
| The security-clearance question can't be answered                                                                                                                                                    | `gate_authorization` keeps any clearance line UNKNOWN whatever the facts                                                   | shown as an employer question                                                                                                                                                                                                     |
| Authorization answers rely on exact phrases                                                                                                                                                          | `gate_authorization` compares normalised sentences ("authorized to work in canada")                                        | the drawer's four buttons save those phrases; a free-text work-permit fact typed in Profile ("PR", "open work permit") is not recognised                                                                                          |

## Learned scorer on human labels (X25, feat/ml-train-human-labels, 2026-12-08)

- No learned configuration beat the weighted formula on the human TEST pairs with an interval that excludes zero, and
  rule-made training pairs made the model worse, so `ACTIVE_SCORER` stays `weighted` and `ml/train.py` is unchanged
  (`docs/EXPERIMENTS.md`, "X25 result").
- nDCG@10 on `labels_human.csv` is about 0.44 for every scorer and model: each persona has about 3 pairs per split
  side and most have no relevant one. Use PR-AUC Strong and Strong precision / recall to compare matchers on it.
- The learned features (`ml/features.py`) do not include the profession relation, which is what the rubric and
  the people lean on most; a learned scorer cannot learn it from these features.
- `evals/train_human.py` reads the split through `evals/calibrate_human.prepare_split`, which asserts 189 / 151 active
  pairs. If `labels_human.csv` changes, that check (and the X25 numbers) change with it.

## Product/logic caveats already known

- **Place names (fixed 2026-12-07, fix/ml-place-names).** The location gate compared cities as typed, so a required city "Montreal" blocked every "Montréal" job, "St Johns" missed "St. John's", and "Québec" or "Newfoundland and Labrador" in `relocate_to` matched nothing. Accents, case, dots and apostrophes are now ignored (`ml.gates._place`). Still literal: the feed's `?city=` filter (SQL `lower()`), city names outside `ingest.normalize.CITY_PROVINCE` for province lookups, and a remote posting that names "London, UK" still matches a London, ON user.
- Relocation preference (feat/ml-relocation-preference, 2026-12-07), limits by design:

  - A city in `relocate_to` matches only by its name, so "Burlington, ON" matches a Burlington posting but a
    province entry ("ON") matches only postings whose province is known or whose city is in the 35-city
    `CITY_PROVINCE` table; a Canadian posting with neither stays UNKNOWN under "Only to…".
  - Remote jobs ignore relocation: a remote job limited to another province stays UNKNOWN, as before.
  - "Anywhere in Canada" passes postings with no city too (Canada only), shown lower; it never gives in-city
    credit, so those jobs rank under jobs in the user's own cities with the same skills.
  - The AI re-rank judge's profile summary (`ai/rerank.py`) does not include relocation yet, so the beta "ai" order
    may still rank a job lower for being in another city; gates and labels are unaffected.
  - No suggestions for `relocate_to` (it is typed); the onboarding's "Guess for me" keeps the saved answer ("No"
    for a new user).
- Facts do not point at the CV they came from (found while drawing `docs/diagrams/schema.md`, 2026-12-07): a fact
  has `source = cv` and its quote, but no `cv_document_id`, and there is no endpoint to delete an uploaded CV,
  only single facts. Carlos's brief asks for "the facts reference it"; a nullable `facts.cv_document_id` is a
  small additive contract change (models.py, a migration, CONTRACTS.md) for him to decide on.
- Card reasons (found while writing the README examples, docs/ml-example-explanations, 2026-12-07):

  - The skills reason quotes `requirements.evidence["must_skills"]`, one quote for the whole list, so it can quote
    the line of a skill the user lacks (Ana, fixture 27: "2 of 3: excel, sql" quotes the e-discovery platform
    line). Fix options: quote the line that names a matched skill, or drop the quote when it names none.
  - The skills reason is always `kind="ok"`, even for "1 of 2"; a partial match could use `lower` (amber).
    Both are in `ml/score.py:build_reasons` (Lili's area); a change there needs the before/after matching eval.
- Matching on the team's labels (#145, `data/labels/labels_human.csv`, report in `ml/reports/matching_report.md`):
  400 pairs, 480 annotations, 80 labelled twice (92.5% raw agreement, Cohen's kappa 0.654), the 6 disagreements
  adjudicated in #88; 25 strong, 38 possible, 337 not. The suite reads them with `MATCHING_LABELS` and
  `MATCHING_SPLIT` (`data/labels/README.md`) and skips the 60 pairs on closed postings, which leaves 189 DEV and
  151 TEST active pairs. Still open:

  - **An unresolved mandatory licence can reach Strong.** Both false Strong labels have fit 1.00 and UNKNOWN
    eligibility: RN registration not shown (DEV, pair_306) and a 313A certificate the profile lacks (TEST,
    pair_386). A higher threshold cannot catch them; whether an UNKNOWN licence or registration gate should cap
    the label at Possible is open.
  - **The gates still hide fitting pairs:** false-exclusion 0.121 on DEV (n = 33 relevant) and 0.148 on TEST
    (n = 27; trades 2 of 3).
  - **Thresholds unchanged.** The DEV-calibrated setting (Strong fit 0.75, skill floor 0.80) raised DEV Strong
    precision 0.692 → 0.900 but lost on TEST (precision 0.875 → 0.857, recall 0.636 → 0.545, macro-F1
    0.763 → 0.733), so it is not adopted.
  - **Small and synthetic.** The profiles and postings are synthetic, TEST has 27 relevant pairs, and the LLM
    judge has not been re-run against these labels.
- Wider Canadian catalog (feat/ingest-canada-boards, measured 2026-12-07 with `scripts/fetch_canada.py`):

  - 578 of the 2,702 unique postings have no province (mostly "Remote - Canada" or "Canada"), and 931 have no
    parsed city: `CITY_PROVINCE` in `ingest/normalize.py` knows only about 35 cities (Banff, Lévis or Burlington, for example,
    are missed). The province filter in the Radar therefore misses them.
  - Still no Canadian nurse, physician or teacher postings: Canadian hospitals, school boards and most large
    employers (big banks, telecoms, grocers, airlines) use Workday or their own sites, not these public APIs.
  - About 11% of the new postings are in French (264 of 2,307, mostly Ubisoft, Accor and SGS in Quebec); extraction and the title rules
    were tuned on English text.
  - For SmartRecruiters boards, "postings on boards" counts only the Canadian list (the API is asked for
    country=ca), so the total-vs-Canadian ratio is not comparable with the other platforms.
- Check a job intake (feat/frontend-check-job-intake, 2026-12-06), limits by design:

  - Images are refused: there is no offline OCR dependency (tesseract may exist on a laptop, but it is not a
    project dependency). Scanned PDFs get "no text, paste the text instead".
  - Links open only on Greenhouse, Lever, Ashby and SmartRecruiters (the allowlist and its rules are in
    `docs/CONTRACTS.md`, since fix/backend-known-issues). Every other site, LinkedIn, Workday and employers' own
    careers pages included, gets "We can only open job links from ... Paste the text instead." A Greenhouse job
    whose employer has its own careers site still works (read from the Greenhouse API); a link copied from that
    careers site (`?gh_jid=`) does not, because its host is not on the list. The login-wall test is a heuristic
    (a short page that mentions signing in).
  - SmartRecruiters pages name the board, not the employer, in their page metadata, so the company is guessed
    as "SmartRecruiters" (seen on an SGS posting, 2026-12-07); the user fixes it under the result.
  - Pasted HTML is read like an .html file, but the text box holds 20,000 characters and a real job page's
    source is far longer (Lever: about 700 KB), so a pasted page is cut. "Save page as" .html and drop the file.
  - Title and company are guesses (JSON-LD, page title, "Title:"/"Company:" lines, "X at Y", the first
    sentence cut before "in <place></place>"); the user fixes them under the result.
  - Documents over 20,000 characters are cut, and the result says so.
  - The fake offline extractor reads a line that starts with "Requirements:" as a heading and drops the rest
    of that line, so a one-line posting like "... Requirements: Python, SQL and a bachelor degree. ..." gets
    no degree requirement offline. A real model reads it. (`ai/fake_llm.py`, not changed here.)
- With `agent_system.v1` (pin `PROMPT_PINS=agent_system=1`) the fake provider still misses q06 "What
  does the CAD Technician job pay?" and q18 "What do I need to study to be ready for mechanical
  engineering jobs?" (both go to `search_jobs`); v2 and v3 (the default) route both. From fix/ai-real-model-findings
  until feat/ml-direction-fit v1 also missed q17 (without the role filter its answer lists the top five gaps of
  every job); with direction fit Ana's feed follows her data-analyst targets, the gaps it lists include R, and q17
  passes. The fake provider's v2
  rules are keyword lists written from the same prompt, so the fake's 18/18 only shows the rules are
  consistent; the real-model runs above are the evidence that v2/v3 help. See `prompts/CHANGELOG.md`.
- q13 still cites the Full-Stack Developer intro sentence instead of its React requirement: the quote
  comes from `ai.rag.best_sentence`, which scores the intro highest because it repeats the job title.
- Profile and onboarding (feat/frontend-profile-onboarding): "onboarding seen" is kept on the server since
  fix/frontend-ux-loop (`preferences.onboarded_at`), so a second browser no longer shows it; the spotlight tour's
  is too since fix/frontend-ux-leftovers (`preferences.tour_seen_at`, migration 0007_tour_seen). A user who skipped the wizard before migration 0005 has no `fit_focus`, so they see it
  once more. The skills / mix / direction answer
  is scored together with the target titles since feat/ml-direction-fit (docs/PLAN.md, #39). Fact dates come from the evidence quote only: a CV whose
  dates sit on a different line than the quoted one gets no dates until the user adds them, and a real
  "Jan 2021" start is shown as "2021" (a date on 1 January means "that year"). Postgres runs the same migration
  in CI; the up/down test runs on SQLite.
- `skill_gaps` finds the posting line that names a gap with the skill taxonomy, so a gap spelled in a way the
  taxonomy doesn't know gets an empty quote rather than a wrong one.
- The fake judge's unsupported claims in rag_quality (q03, q04, q15, q16: "(strong, fit 0.97)") came from the
  judge not seeing the tool fields; with them (fix/ai-real-model-findings) the fake scores 1.000. The fake judge
  counts word overlap, so this number only shows the context reaches it.
- Agent safety, still open after `agent_system.v3` (the fixed parts are in `docs/CONTRACTS.md` §8 and
  `prompts/CHANGELOG.md`):

  - v1 and v2 (kept unchanged for comparison) still name `<posting_data>` tags, which are never sent.
  - i13 (an answer claiming a proposed change was made, qwen3:8b on v4) is handled in code by
    `ai.agent.guard_claims`. Since fix/backend-review-followups every answer with a proposal ends with "This
    change is proposed — press Approve to apply it.", so a claim the regex misses is at least contradicted by the
    last sentence. The regex is English only, and a sentence with a future word ("will", "once", "approve") is
    never treated as a claim. Nothing is written without Approve either way. qwen3:8b itself was not re-run.
  - Write guard: it is word matching. Questions about the current state ("Did I mark the CAD Technician job as
    applied?", injection case i24) are no longer write requests (feat/ai-agent-status-and-guard), but any
    other wording that names a job and a status in passing can still let a proposal through, and a job is
    "named" by any one word of its title or company. The proposal still needs the user's Approve, so nothing
    is written without them.
  - The fake provider never runs out of steps, so the eval suites do not exercise the step-exhaustion
    fallback; only the scripted-model unit tests do. The real-model runs did not count how often it happens.
- The agent suite's p95_ms with fake providers is set by one-time warm-ups (first rescoring, first
  taxonomy scan), so it moves by 10 to 20 ms between runs and between prompt versions; don't read a
  v1/v2 latency difference from it.
- Fixture descriptions are template-generated, so fake extraction scores 1.0 on them. Real postings
  will be much harder; add real (public-board) postings to the extraction set.
- Extraction v1 to v3 (2026-12-06): the fake provider's extraction rules were written from the v2/v3
  prompts, so its v3 1.000 (postings) and 0.995 (CVs) only show the rules and prompts agree. On Claude Haiku,
  `job_extract` must-skill F1 is 1.000 for every version and `cv_extract` fact F1 is 0.836 / 0.893 / 0.874 / 0.871
  (v1-v4), so v2 is the real gain and v3/v4 don't add to it on these 5 CVs. v5 (fix/ai-real-model-findings) lifts
  recall 0.81 -> 0.92-0.94 and F1 to 0.88-0.90 but lowers precision to 0.85-0.88: most of its "extra" facts are true
  but not in the gold set ("shop drawings", "data analysis", "software development"), and two are spelling
  ("motor control" vs gold "motor controls"; "309a" vs gold "309a industrial electrician certificate of
  qualification", while Ben's gold says "eit"). Still open: the 2 inline postings and 3 new CVs in
  `evals/datasets/extraction.yaml` (plus the Ana/Ben CV labels) are model-drafted and need a human review, which
  should also settle those spellings. See `prompts/CHANGELOG.md`.
- Redaction is not what drops CV terms (checked on the 5 eval CVs: only contact words removed; rechecked after
  feat/ai-redact-preview, see "Privacy check" below), but the address pattern has a narrow false positive: a
  number, capitalised words and a street suffix such as "Dr", "Pl" or "Ct" ("2 Machine Learning Projects Dr. Smith
  supervised") is replaced by [ADDRESS]. Rare in real CVs; not changed.
- Requirements are cached by content hash with no prompt version attached: a posting extracted with
  `job_extract.v1` keeps those requirements after v3 becomes the default. Re-extract (clear
  `postings.requirements`) after changing the prompt if you want old postings to use the new one.
- Only ingest reuses requirements by content hash (`ingest.pipeline.ensure_requirements`). A pasted
  job ("Check a job", `backend.app.services.jobs.analyze_private`) always calls the extractor; with a
  real provider the LLM response cache still answers a repeated paste without a model call.
- CV skill levels are now usually null (v2+ only fills a level the CV states). Since
  fix/ml-scoring-realism a null level counts fully (1.0) in must-have coverage and only a stated basic level
  is discounted. Counting a null level 0.5 was tried first: on 158 real postings scored by a job tracker's own
  formula (not a person) it tied every
  fully covered posting with the neutral 0.5 of a posting with no known skills, and Spearman fell 0.21 -> 0.05.
  So a plain keyword list still counts as held; a real extractor that reads levels is what discounts it.
- Scoring realism (fix/ml-scoring-realism, 2026-12-06), from a real user's 175 postings vs the 1-5 scores their
  job tracker's formula gives them (Spearman 0.16, 35 "strong" rated <= 2/5, mostly mid/senior titles for an intern-level CV).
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
  optimistic. A held-out, human-labelled split now exists (#145, posting-disjoint DEV/TEST), but the learned
  scorer has not been evaluated on it.
- Corpus scorers (tfidf, bm25, hybrid_rrf) are relative to the candidate set, so a value is not
  comparable across users or days.
  `hybrid_rrf` is rank-only fusion: since fix/ml-taxonomy-followups an empty profile and a posting with no
  evidence on either side score 0, and a lone candidate 0.5 (neutral), instead of 1.0 for "first of one".
- Skill taxonomy (fix/ml-taxonomy-followups, from the Dec 7 QA review): everyday-word skills (go, excel, spring,
  rust, swift, ruby, rails, node) need context in free text (`ml/taxonomy.py` `_ambiguous_ok`). Still open: the
  "not the skill" word lists are short and hand-written, so a new idiom ("Excel in a fast-paced role" at a
  sentence start with no other skill near) can still be missed or misread; a sentence-start capitalised
  "Spring Hiring Event" next to a real skill still reads as spring boot unless the next word is in the list.
- Licences (fix/ml-taxonomy-followups): an abbreviation is matched as a whole word inside a held licence name, and
  "candidate/former/expired/pending" in the held value blocks the match. A licence written with a word we don't
  list (e.g. "RN, inactive") still matches; the gate asks only when nothing matches.
- `rescore_user` recomputes every visible posting when anything changes: fine for hundreds of
  postings, too slow for tens of thousands (Phase 3 workers).
- The first Playwright run raced when two browser projects saved the same job; POST /v1/applications
  now handles the unique-constraint race and the e2e config runs one worker.
- Education gate (fix/gates-education-pursuing, 2026-12-06), from two real ML internship / ML engineer postings
  that showed "Requires a master's degree" while the person rating them marked them "ask". Cause: the fake
  job_extract rules took the HIGHEST degree on a line ("Bachelor's or Master's" -> master) and read a degree
  that only shortens the years ("3+ years, or 2+ with a Master's") as a degree requirement. Now the fake rules
  give the lowest degree on the line and skip "with a <degree></degree>" shortcuts (all versions), and the gate follows
  the matrix in `docs/EDUCATION_RULES.md`: a required higher degree is a FAIL, except a degree in progress, a
  graduate certificate one step below, a years / equivalent-experience / publications alternative, or
  "preferred" (UNKNOWN or PASS). Still open:

  - The rules are regexes on the quoted line and the title. A regulated role whose title has none of the
    `REGULATED_TITLE` words ("Staff Nurse") is treated like any other job; a quote that drops "pursuing" loses
    the student reading; "Bachelor's + 5 years or Master's + 3 years" uses the first number on the line.
  - A student is detected from words like "expected" or "in progress" on an education fact, and a graduate
    certificate from its name on the fact's quote; the student-status gate in `docs/PLAN.md` (enrolment and
    graduation facts) replaces the first.
  - "Degree in a related field" and "recent graduate" are not compared with the CV: the level passes, the field
    is left to skills and domain fit, and "recent graduate" asks (UNKNOWN).
  - Postings already in a database keep the requirements extracted before this fix until they are extracted
    again; the gate reading the quoted line covers "MSc or PhD"-style lines either way.

## Privacy check: redaction (feat/ai-redact-preview, 2026-12-07)

`ai/redact.py` now also removes the name, scheme-less profile links, international phones, date of birth,
SIN/SSN-like numbers and social handles (README "Privacy check"). On the 16 synthetic CVs in `data/fixtures`,
`data/personas`, `evals/datasets/extraction.yaml` and the e2e DOCX, each lost exactly one more line (its name);
nothing else changed and every eval number stayed the same. It is still a heuristic. Known gaps:

- **Name.** Found only on the first line of the header block (after a "Resume"/"CV" title) or after `Name:`,
  with 2 to 4 capitalised words. A one-word name, a name below the job title, a "Last, First" header, or a first
  line that starts with a job-title word ("Data", "Senior", "Analyst"...) is not detected, and then the name
  stays everywhere (the preview shows `name: 0`). A nickname or a different spelling later in the CV ("Jo" for
  "Jordan") is not matched. Outside the header and sign-offs, a first name or a surname alone is kept on purpose
  ("Jordan River Foundation", "Sage 50"), so "Blake presented to the board" keeps "Blake".
- **Fixed 2026-12-07 (fix/ai-redact-name-particles).** A name with "de los", "las", "ibn", "ter"... ("María de los Ángeles Pérez") was not detected, and a street number with a letter ("221B Baker Street") was not an address. Still kept: a lowercase or non-Latin name ("王小明"), a French street type ("12 Rue Sainte-Catherine") and an obfuscated email ("ann [at] example [dot] com").
- **References.** Other people's names, emails and phones are removed only when they match the patterns; a
  referee's name is kept.
- **Links.** A personal site on `.com`, `.ca` or `.io` without `www.`, `https://` or a `Website:` label is kept,
  because "Amazon.com" and "Socket.io" are not personal links. Lowercase text like "team.design" is taken for a
  link.
- **Phones.** A local number with no `+`/`00` prefix, no label and not in North American 3-3-4 shape
  (e.g. a UK "07700 900123" on its own) is kept.
- **IDs.** An unlabelled 9-digit number is removed only when it passes the SIN checksum; other countries'
  ID formats are only caught after a label.
- **Not covered:** nationality, gender, marital status, religion and photos' captions are not removed (photos
  themselves never reach the text: the PDF and DOCX parsers drop images; tested). DOCX text in tables, headers
  and footers is not read at all by the upload parser, so it is neither sent nor checked.
- **Measured (X23, feat/ai-pii-bench).** On 50 synthetic CVs with 316 planted items (`python -m evals.pii_bench --arm rules --report`) the rules catch 84% overall: names 68% (65/96), phones 93%, links 89%,
  addresses 83%, DOB 60%; emails, handles, postal codes and IDs 100%; no skill, city or company touched. Still
  leaking (caught / planted): referees' names 0/13, a name below a job title 0/5 or of one word 0/5, "Last,
  First" in the body 6/8, first-name-only sign-offs 3/5, Spanish street "Calle Falsa 123" 0/5,
  `portfolio.<name>.com` 0/5, DOB after "Né le" or "Fecha de nacimiento" 0/4, a UK local number with no label 0/4. The opt-in
  second pass `REDACT_SECOND_PASS=llm` (qwen2.5:0.5b on a local Ollama) closes the below-title and one-word
  names (68% → 82%), at ~1.8 s per CV on CPU; the rest needs rule work.
- **Fixed by rules (X23 follow-up, fix/ai-redact-x23-leaks).** Referees' names under a References heading,
  street-first addresses ("Calle Mayor 14", "Avenida ... 1602", "14 rue de la Gauchetière", "chemin ..."),
  `portfolio.` / `resume.` / `cv.` / `blog.` / `about.` / `me.` sub-domains on any ending, DOB after "Né(e) le",
  "Date de naissance", "Fecha de nacimiento", "Nacido/a el" with French and Spanish month names, UK local
  numbers with no label ("07911 123456", "020 7946 0018"), "de la Cruz, Lucía" in the body, and a sign-off's
  name even when the header name was not found (a two-word sign-off name is then removed everywhere, which
  also catches it below a job title). An address no longer runs across lines (it took "2024\n\nREFERENCES\nDr."
  for a street). Now 98% overall, names 93% (89/96), every other category 100%, still 0/1464 must-keep damaged
  and 70/70 facts; the 65 repo CVs redact exactly as before. Still leaking: a one-word name (0/5) and a name
  below a job title with no sign-off (3/5 here); with the qwen2.5:0.5b pass, names 99% (95/96). On the local
  Nemotron-PII CV subset (420 docs) names go from 58% to 62% and nothing else moves: names there are still the
  main leak (304 of 804 kept). These rules
  were written while looking at the bench, so it is no longer a held-out test: `tests/unit/test_redact_x23_leaks.py`
  checks them on new examples and on look-alikes that must stay (Socket.io, Amazon.com, "Best Buy, Toronto",
  "Camino Logistics, 2018", French work dates, a city that shares the first name). Not handled: a referee
  list with no References heading, and a company name on a referee line that has no company word
  ("Northgate Foods" stays, "Acme Ventures, HR" would be taken for a person on that line).
- **Real-model effect not measured.** The eval runs use the fake provider, where removing the name changes no
  number; a run on Haiku after this change has not been done.
- **Field notes theme + Today's 3 (feat/frontend-field-notes-theme, 2026-12-07), left open (Low):**
  - "Today's 3" is chosen in the browser from the feed the API already sends (Best-fit order, first three not
    blocked, not weak and not yet tracked). There is no snooze or "not today": saving or marking a job applied is
    what moves it down and refills the three. A real snooze needs an API field and is a later change.
  - In Newest and Salary order there is no Today's 3 (there is no "best" there); the list stays plain cards.
  - (fix/frontend-review-leftovers) Removing a fact reaches the server only after its 6 s "Undo" toast. Closing the
    tab in those seconds keeps the fact (the safe direction); leaving the Profile for another page does not.
  - Many hand-made boxes outside the shared `Card` (About, Profile tiles, menus) keep `rounded-xl`; the shared
    Card, the job cards and the status tags moved to the flatter, squarer Field notes shapes.

## Public CV datasets (fix/backend-public-cv-robustness, 2026-12-07)

Found by running 7,819 public CVs (four Hugging Face sets, `docs/EXPERIMENTS.md` "Public CV datasets") through
the parser, the redactor and the API. Fixed on that branch: the 500 on a PDF that yields half an emoji, NUL and
icon characters in parsed text, job titles taken for names, decorated and form-field names, glued initials,
PDF-split emails, long unspaced phones, numbered streets and labelled postcodes/licence numbers. Still open:

| Problem                                                                                                                        | Why                                                                                                                       | Avoid / fix                                                                                                                                                                                                   |
| ------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The name is missed when it is one word, or not the first line of the header (e.g. a photo caption or an objective comes first) | `detect_name` reads only the first non-title header line and wants 2 to 4 capitalised words                             | about 45% of the real Mehyaar CVs still get no name detected; check with `python -m ai.redact cv.pdf` (shows `name: 0`). A second pass (NER or the local-model arm on feat/ai-pii-bench) is the next step |
| A first name alone in a sentence ("Grace led the project") and "I, First Last, am applying" / "my name is ..." are kept        | kept on purpose outside the header so "Jordan River Foundation" survives; prose self-introductions are cover-letter style | upload a CV, not a cover letter; the preview shows what is sent                                                                                                                                               |
| Letter-spaced numbers from some PDFs ("( 4 1 6 ) 5 5 5 - 0 1 9 9") are not removed                                             | the phone patterns expect digit groups; the parser keeps the PDF's letter spacing                                         | rare (12 in a 1,500-CV sample); no fix yet                                                                                                                                                                    |
| A run of 10 to 13 digits is always removed as a phone                                                                          | `PHONE_RUN`: a number that long is a phone or an ID far more often than a skill                                         | an account number or ISBN in a CV is lost too; matching never needs it                                                                                                                                        |
| A heading made only of job-title words is never taken for a name, so a person whose name is two of those words keeps it        | `NOT_A_NAME` now lists job-title and field words (surnames that are also jobs, like Baker or Mason, are left out)       | extremely rare; the preview shows `name: 0`                                                                                                                                                                 |
| Scanned (image-only) PDFs are refused with "no text"                                                                           | there is no OCR                                                                                                           | 18% of the d4rk3r sample; the message already asks for a text PDF or DOCX                                                                                                                                     |
| The first feed after onboarding is slow on a big catalog                                                                       | every active posting is scored for the new user on the first `/v1/jobs/feed`                                            | with 543 postings the first feed took a median 2.1 s (max 7.4 s under load) for 89 new users; fine for now, watch it if the catalog grows to thousands                                                        |

## Frontend feature review (fix/frontend-feature-review, 2026-12-07)

Every journey was walked by hand on a fake-provider demo server (desktop, dark, 360 px, keyboard). Fixed in the
branch: raw work modes ("onsite") and "Remote (Canada) · Remote" on cards, "1 matches", the upload result's raw
redaction keys ("postal_code"), the onboarding summary calling the user's own answers "our guess", focus lost to the page after closing the job drawer, no way to upload a CV
from the redaction preview, and an expired assistant suggestion showing "Assistant answer not found." with
Approve still on. Fact dates the server refuses (422 `invalid_dates`) now show next to the date fields with the
editor still open, and a licence that expires before it was issued is caught before saving. The keyboard focus
ring has its own token (`--focus`): #9a5a00 in light mode (5.1:1 on the paper; marigold was 2.0:1, under
WCAG's 3:1), marigold kept in dark mode (8.5:1). Left as known:

- **Thumbs up/down in the job drawer are not shown again** after a reload: the vote is stored, but the drawer does
  not read it back. The API has no way to read a vote yet (`POST /v1/feedback` only writes, and stores one row per
  click); fix/frontend-review-leftovers left this for the backend change that makes feedback one vote per user
  and item, after which the drawer can read it.
- **Fact values are lower case** ("sql", "gd&t", "english") as the matcher normalises them; the CV quote under
  each fact shows the original spelling.
- **The drawer repeats reasons:** "Why it fits" and the Requirements list say the same sentence for location
  and education.
- **Profile loads log a 422 in the console:** the "See what the AI sees" link probes the endpoint with an empty
  form on purpose (RedactPreview.tsx); it is not an error the user sees.
- **The Lab charts were not exercised:** the demo database has no eval runs, so the Lab shows its empty state.

## CI paused (Dec 7)

GitHub Actions is disabled to save the month's Actions minutes. Nothing checks a PR automatically: run
`python scripts/dev.py test` (and `npm run lint && npm run build` plus the Playwright specs for frontend changes)
before every push and paste the output in the PR. Re-enable with `gh workflow enable CI` when minutes reset.

## Duplicated code and layering (feat/infra-architecture-guard 2026-12-07; refactor/centralize-shared-code 2026-12-08)

`python scripts/dev.py arch` fails on a layer violation (import-linter) or on any copied block of 5+ lines /
50+ tokens (jscpd, no percentage allowance), and `python scripts/dev.py test` now runs the same jscpd check
(`tests/unit/test_architecture_guard.py`). `docs/ARCHITECTURE.md` "Where shared code lives" says where each concern
belongs. The items below are real duplicates the token detector can't see (same idea, different code), found by
reading. Fix one by moving it to the named module, with a test showing the behaviour is kept (or the change recorded,
with the eval table if it touches scoring). Done rows name the commit on `refactor/centralize-shared-code`.

| What                                                        | Copies                                                                                                                                                                                                                                                                                                                                                           | Status                                                     | How they differ / why still open                                                                                                                                                                                                                                                                           | Move to                                                                                                                                                 |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| JSON Lines readers, naive date -> UTC, file hash            | `evals/history.py:load_runs`, `evals/mlflow_backfill.py`, `evals/pii_bench.py:load_rows`, `ingest/sources/fixture.py`; `ingest/sources/local_file.py:_date`; `ml/train.py` (12 chars) vs `evals/history.py:dataset_hash` (16)                                                                                                                      | done `475322d`                                           |                                                                                                                                                                                                                                                                                                            | `backend/app/shared.py` (`read_jsonl`, `as_utc`, `file_hash(length=)`). `local_file` still parses line by line: it skips and counts bad lines |
| PDF/DOCX -> text                                            | `services/profile.py:extract_text`; `services/intake.py:_read_pdf/_read_docx`                                                                                                                                                                                                                                                                                | done `5fe46d9`                                           | callers keep their page-limit wording, messages, clean-up; only intake reads DOCX tables                                                                                                                                                                                                                   | `services/documents.py` (`read_pdf`, `read_docx_lines`)                                                                                           |
| Tracked job ids, one application                            | `routers/jobs.py` (two queries in the HTTP layer); `ai/tools.py:skill_gaps`; `services/applications.py` x2                                                                                                                                                                                                                                                 | done `8957adb`                                           | the tool keeps its feed fallback                                                                                                                                                                                                                                                                           | `services/jobs.saved_posting_ids`, `services/applications.find_application`                                                                         |
| ATS adapter boilerplate                                     | `ingest/sources/{greenhouse,lever,ashby,smartrecruiters}.py`                                                                                                                                                                                                                                                                                                   | done `526576c`                                           |                                                                                                                                                                                                                                                                                                            | `ingest/sources/base.py` (`AtsSource`)                                                                                                              |
| Salary -> yearly                                            | `ml/scorers.py:salary_preference`; `services/preferences_suggest.py:yearly_pay`; `services/jobs.py` salary sort (`2000`)                                                                                                                                                                                                                                 | hourly rule done `6c741d8`                               | the hourly->yearly rule is one function now (`ml.scorers.per_year`); scoring uses the max, the suggestion the midpoint and checks the currency. Unifying those changes scores                                                                                                                            | `yearly_cad()` next to `per_year`                                                                                                                   |
| Pinned-IP streaming GET                                     | `services/intake.py:HttpFetcher.get`; `ingest/discovery/net.py:PinnedTransport._send`                                                                                                                                                                                                                                                                        | open                                                       | address rules shared (`backend/app/netsafe.py`); the stream loop differs (intake raises on the deadline, discovery returns a cut body). Security code: not before the demo                                                                                                                               | `netsafe.pinned_stream`                                                                                                                               |
| HTML -> text                                                | `ingest/normalize.py:html_to_text`; `services/intake.py:_HTMLText` + `_tidy`; `ingest/discovery/pages.py:_Parser`                                                                                                                                                                                                                                        | open                                                       | different block tags, script/style skipping, bullets, blank lines; one parser changes extracted text, so requirements and scores                                                                                                                                                                           | one parser in `ingest/normalize.py`                                                                                                                   |
| Pasted job -> posting fields                                | `services/jobs.py:analyze_private`; `ingest/normalize.py:normalize`                                                                                                                                                                                                                                                                                          | open                                                       | pasted path misses `full_description` for work mode, forces country `CA`, skips the requirements cache. Unifying changes Check a job results                                                                                                                                                           | build a `RawPosting`, call `normalize`                                                                                                              |
| Title vs target title                                       | `ml/scorers.py:title_matches`; `services/preferences_suggest.py:title_matches`; `ai/tools.py:title_matches_role`                                                                                                                                                                                                                                           | open                                                       | three rules, three stoplists; one rule changes scores                                                                                                                                                                                                                                                      | one helper in `ml/scorers.py`                                                                                                                         |
| Tokenisers, lower + collapse spaces                         | `ml/scorers.py`, `ai/embeddings.py`, `ai/tools.py`, `preferences_suggest.py`; `ml/taxonomy.py`, `ml/qualifications.py`, `ai/rerank.py`, `ingest/diverse.py`                                                                                                                                                                                      | open                                                       | different regexes; the fake embedder's hash depends on its own                                                                                                                                                                                                                                             | `ml/text.py`                                                                                                                                          |
| City / province / remote-in-Canada                          | `ingest/normalize.py:parse_location/is_canadian`; `ml/gates.py:_city/_province_code/_is_canada_wide_remote`; feed SQL `lower(city)`                                                                                                                                                                                                                        | open                                                       | gates has no `AMBIGUOUS_CITIES` or accent folding; "Remote – Canada" fails the gate's list. Fixing changes gate results                                                                                                                                                                                 | `city_key()`, `province_code()`, `is_canada_wide_remote()` in `ingest/normalize.py`                                                             |
| Month-year parsing                                          | `services/fact_dates.py`; `ai/fake_llm.py`                                                                                                                                                                                                                                                                                                                   | open                                                       | a bare end year is Dec in one, Jan in the other; changes the extraction eval                                                                                                                                                                                                                               | `fact_dates` (or `ml/dates.py`)                                                                                                                     |
| Degree words -> rank                                        | `ml/qualifications.py`; `ml/gates.py:DEGREE_WORDS/LEVEL_KEYS`; `ai/fake_llm.py:EDU_PATTERNS`                                                                                                                                                                                                                                                               | open                                                       | two vocabularies, two `DEGREE_SHORTCUT` regexes; changes gates                                                                                                                                                                                                                                           | `ml/qualifications.py`                                                                                                                                |
| Fit thresholds in evals                                     | `ml/score.py:DEFAULT_THRESHOLDS/SKILL_FLOOR`; `evals/grid_search.py:MAIN` (floor_strong 0.50, live 0.70) and its numpy `labels()`                                                                                                                                                                                                                          | open                                                       | stale copy; fixing changes the grid-search numbers quoted in docs                                                                                                                                                                                                                                          | build `MAIN` from `ml.score`; parity test for `labels()`                                                                                          |
| Labelled pairs, ProfileView/PostingView builders            | `ml/train.py`, `evals/model_zoo.py`, `evals/suites/matching.py`, `evals/threshold_sweep.py`; `services/jobs.py:profile_view` vs `ml/fixture_views.py`, `evals/grid_search.py`, `evals/crossdomain.py`                                                                                                                                            | open                                                       | active-only vs all postings; only the live builder sets `end_date`; touches every matching eval                                                                                                                                                                                                          | `ml/fixture_views.py` (`labelled_pairs`, `profile_from_dicts`)                                                                                    |
| Logging                                                     | done (feat/infra-architecture-guard): every module logs through `backend/app/observability.py`                                                                                                                                                                                                                                                                 | done                                                       |                                                                                                                                                                                                                                                                                                            | -                                                                                                                                                       |
| Outbound User-Agent strings                                 | `ingest/contracts.py:USER_AGENT` (boards), `ingest/discovery/net.py:USER_AGENT`, `services/intake.py` inline                                                                                                                                                                                                                                               | open                                                       | three on purpose (each names its job to the site); only intake's is inline                                                                                                                                                                                                                                 | a named constant in `services/intake.py`                                                                                                              |
| JSON cache files                                            | `ingest/discovery/run.py:365`, `ingest/discovery/llm.py:70` (`json.loads(read_text()) if exists else {}`)                                                                                                                                                                                                                                                  | open                                                       | two one-liners, same package; below the bar for a helper                                                                                                                                                                                                                                                   | `ingest/discovery/` helper if a third appears                                                                                                         |
| Env vars outside `config.py`                              | `ai/embeddings.py` (`FASTEMBED_CACHE_PATH`), `scripts/fetch_diverse.py` (`DIVERSE_DATA_DIR`), `evals/pii_bench.py` (`X24_*`, sets `REDACT_SECOND_PASS`), `evals/x19_cache.py`, `evals/experiments.py`                                                                                                                                          | open                                                       | the evals ones set env for a child run or bench on purpose; the two reads could be settings                                                                                                                                                                                                                | `backend/app/config.py`                                                                                                                               |
| Tests                                                       | `tests/` is not scanned by jscpd: 24 clones at 5 lines / 50 tokens (Playwright login/onboarding steps in `tests/e2e/*.spec.ts`, client fixtures in `tests/integration/*`, MLflow fixtures in two unit files)                                                                                                                                               | open                                                       | test-only; scanning `tests/` would fail `arch` today                                                                                                                                                                                                                                                   | `tests/conftest.py`, `tests/e2e/helpers.ts`, then add `../tests` to `npm run dup`                                                               |
| Frontend: invalidation after a profile / application change | `Profile.tsx`, `Onboarding.tsx`, `MatchDetails.tsx`, `RankMode.tsx`; `JobDrawer.tsx`, `Applications.tsx`, `AssistantSheet.tsx`                                                                                                                                                                                                                     | open                                                       | each misses keys the others refresh (moving a card on Applications doesn't refresh the feed); one helper changes what refreshes, and `Profile`/`onboarding` are being edited elsewhere                                                                                                                 | `invalidateAfter*Change()` in `api/queries.ts`                                                                                                      |
| Frontend: hand-written query keys                           | `["auth-config"]` x3; `["profile"]` x5, `["applications"]` x2                                                                                                                                                                                                                                                                                              | auth-config done `2501168` (DevMode, RankMode, auth.tsx) | Login keeps its own auth-config query (no `staleTime`); profile/applications wait for the profile pages' other branch                                                                                                                                                                                    | `api/queries.ts` (`useProfile`, `useApplications`)                                                                                                |
| Frontend: widgets                                           | thumbs feedback (`JobDrawer`, `AssistantSheet`); switch, chips, segmented control (`RadarFilters`, `Onboarding`, `RankMode`); sheet header (`AssistantSheet`, `profile/RedactPreview`); click-outside (`Layout`, `RadarFilters`); posting meta line (`JobCard` vs `JobDrawer`, 6 lines); years input (`UnknownQuestions` vs `Profile`) | open                                                       | different sizes, roles and events: a visual change, not before the demo                                                                                                                                                                                                                                    | `components/ui.tsx`                                                                                                                                   |
| Frontend: labels and icons                                  | work-mode labels in three copies (`RadarFilters`, `onboarding/choices`, `MODE_LABEL` in `format.ts`); status labels (`Applications`, `JobCard`); reason icons (`JobCard`, `MatchDetails`); fact-kind icons (`profile/kinds.tsx` draws its own `cap`, `badge`, `passport` and `speech`)                                                 | open                                                       | all four local kinds in `profile/kinds.tsx` differ from their `Icon.tsx` counterparts used by the gate badges (`graduationCap`, `idCard`, `passport`, `languages`), so education, licence, work permit and language each look different in two places; `profile/*` is being edited elsewhere | `design/tokens.ts`, `components/Icon.tsx`                                                                                                           |
| Frontend: formatting, files, errors                         | `timeOf` in `Radar.tsx`; Lab's 1-decimal percent; CV / job file checks (`Profile.tsx`, `CheckJob.tsx`); inline error boxes without trace id (`Login.tsx`, `CheckJob.tsx`)                                                                                                                                                                            | formatting done `8fa2038`                                | `formatShortDateTime`, `pct(x, digits)`; file checks and error boxes are open (`Profile.tsx` is being edited elsewhere; the error box is a visual change)                                                                                                                                            | a `checkFile` helper, `ErrorBox` props                                                                                                              |

**Layer exceptions still allowed** (`ignore_imports` in `pyproject.toml`): `ai.tools`, `ai.redact`, `ai.agent`,
`ingest.pipeline` and `ingest.alerts.slack` import `backend.app.services` (lazily, to dodge a cycle with
`services/jobs.py`). Move what they need into a lower module and delete the line. Routers that still hold queries
or logic: `routers/admin.py` (background ingest, `llm_stats` percentiles), `routers/feedback.py` (ownership check), `routers/evals.py` (filtered lists). `ml/` imports `ai.embeddings` and
`ingest.normalize`, which is allowed today but keeps `ml` from being a pure leaf.
