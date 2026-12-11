# Engineering rules

The short list every change follows. It restates nothing new: it collects rules that already live in
[AGENTS.md](../AGENTS.md), [ARCHITECTURE.md](ARCHITECTURE.md) ("Where shared code lives", "Layers"),
[CONTRACTS.md](CONTRACTS.md) and [OBSERVABILITY.md](OBSERVABILITY.md), and says how each one is checked. If this
file and one of those disagree, those win; fix this file.

| Check | Command | What it catches |
|---|---|---|
| Lint | `python -m ruff check .` (ruff 0.17.6, 120 chars) | style, imports, bugbear |
| Layers + copy-paste | `python scripts/dev.py arch` | import-linter contracts, jscpd clones |
| Rules below | `python scripts/check_rules.py` (report) / `--strict` (gate) | env reads, LLM/embedding clients, model ids, blocking async routes, module docstrings, prompt files |
| Tests | `python scripts/dev.py test` | ruff + import-linter + pytest (includes `tests/unit/test_check_rules.py`) |

`check_rules.py` is report-only for now: `main` still has open violations (listed by the script), so `--strict` is
not wired into `dev.py test` yet. Deliberate exceptions live in its `ALLOWLIST`, one line of justification each.

## 1. Layering

```
frontend/src  --HTTP /v1 via api/client.ts-->  backend/app/routers  -->  backend/app/services  -->  ml / ai / ingest
                                                (imported only by main.py)                         (ml: pure functions)
evals  -->  anything            nothing in backend / ml / ai / ingest imports evals
```

- Routers are thin: parse the request, call one service, shape the response. Routers never import each other;
  shared route code goes in `auth.py` or a service.
- `ml/` is pure scoring on `ProfileView` / `PostingView`: no database, no HTTP, no services.
- `ai/` and `ingest/` do not import `backend.app.services` (five listed exceptions in `pyproject.toml`, each with a
  KNOWN_ISSUES row; never add one without that row).
- The `contracts.py` files are leaves: no services, models or providers.
- These are the import-linter contracts in `pyproject.toml [tool.importlinter]`; `dev.py arch` enforces them.
- Before writing a helper, find its home in ARCHITECTURE "Where shared code lives". One implementation per concern.

## 2. Configuration in one place

Every setting and env var is a field on `Settings` in `backend/app/config.py`; code calls `get_settings()`.
No `os.environ` / `os.getenv` reads elsewhere. Allowlisted: `scripts/dev.py` (runs before the venv and builds
child-process env) and `evals/x19_cache.py` (saves and restores env around an experiment). New settings get a fake
value in `.env.example` and a line in CONTRACTS §2 in the same PR.

## 3. Models: LLMs, embeddings, prompts

- **LLM calls** go through `ai/llm.py`: feature code calls `complete_json(prompt_name, values, Schema, purpose=...)`,
  which picks the provider with `get_provider(role)`, logs metadata to `llm_calls` and caches. No `openai`,
  `anthropic`, `boto3`... imports, provider construction, endpoint URLs or hard-coded model ids outside `ai/llm.py`
  and `config.py`. Documented exceptions:
  - `ai/redact.py` second pass: talks to a **local-only** model on purpose, so CV text never reaches the cloud
    provider before redaction is finished (`REDACT_*` settings).
  - `ingest/discovery/` (company discovery, CLI experiment, not served by the app): own local Ollama call and
    inline prompts.
  - `evals/pii_bench.py`: benchmarks that local second pass the same way `ai/redact.py` calls it.
- **Embeddings** go through `ai/embeddings.py` (`get_embedder`, `embed_one`, `cosine`); nothing else imports
  `fastembed` or `sentence_transformers`. One entry point turns text into vectors: code with a session calls
  `ai.embedding_cache.embed_cached(session, texts)` (memo, then the `embedding_cache` table, then the embedder for
  the misses only, written back); `ml/` calls `embed_one`, whose memo the service warms first
  (`services/jobs.warm_embeddings`). Never `get_embedder().embed(...)` directly: it skips the cache and, with Titan,
  pays again for every text.
- **Prompts** live only in `prompts/<name>.v<N>.md` with a YAML header, loaded by `ai/prompts.load` (CONTRACTS §7).
  A prompt with eval runs recorded against it is never edited in place: add `<name>.v<N+1>.md` and a
  `prompts/CHANGELOG.md` line, so the Lab can compare versions.
- **CV text** goes through `ai/redact.py` before any model sees it.

## 4. Routes and users

- Every route except `/health`, the public auth config and sign-in depends on `current_user` (or `admin_user` for
  Lab routes) and passes `user` to the service. Every query that reads user data filters by `user.id`; posting
  visibility uses `ai/rag.visible_clause`. A user id never comes from the request body.
- Routes that call an LLM depend on `llm_quota`, so the per-user and global limits apply.
- **No blocking work in `async def`.** A route that does DB, file, network, LLM or embedding work is a plain `def`
  (FastAPI runs it in a thread pool). Use `async def` only to `await` the upload read, then hand blocking work to
  `run_in_threadpool`. `check_rules.py` flags calls to known blocking functions inside `async def` routers/services.
- Errors are `AppError(status, code, message)` from `backend/app/errors.py`; responses carry `trace_id`.

## 5. Secrets and personal data

- No keys in Git; `.env` is ignored, `.env.example` has fake values. Synthetic or public job data only, no real CVs.
- Never log CV text, prompts, model replies, emails or field values. Log with `backend/app/observability.py`
  (`log_event`, `timed`): counts, sizes, ids, durations. See OBSERVABILITY "What is logged, and what never is".

## 6. Tests and evals

- A behaviour change ships with a unit test (`tests/unit`, no network, GPU or key: use the `fake` providers and
  fixtures). API changes add an integration test.
- A change to a prompt, scorer, threshold, model or retrieval setting includes the before/after
  `python scripts/dev.py eval` table in the PR. Thresholds are imported from `ml/score.py`, never copied.
- Run `python scripts/dev.py test` before every push and paste the real output (CI also runs on every push and PR, AGENTS.md rule 6).

## 7. Comments

- Every Python module in `backend/`, `ai/`, `ml/`, `ingest/`, `evals/` starts with a 1-4 line docstring: what it
  owns and where it fits. TypeScript modules start with a short header comment.
- Docstrings on public functions, classes and routes that are not obvious: purpose, inputs/outputs, side effects
  (DB writes, network/LLM calls, files), and the why when it is not obvious.
- Inline comments only for what the code cannot say: thresholds, invariants, security or privacy reasons,
  ordering constraints.
- Not: restating names, narrating lines, history ("changed in PR #12"), emoji. English, 120-char lines.

## 8. Pull requests

- Branch `feat|fix|docs|infra/<area>-<thing>` from `main`; never push to `main`. Commits use your own git identity,
  no AI co-author trailers; AI use goes in `AI_USE.md`.
- Small PRs: one concern each. Shared contracts change only in small additive PRs reviewed by their owner, with
  CONTRACTS.md updated in the same PR.
- The PR body has a verification table (check, command, result) with real output: `dev.py test`, `dev.py arch`,
  `check_rules.py`, and `dev.py eval` when rule 6 applies.
