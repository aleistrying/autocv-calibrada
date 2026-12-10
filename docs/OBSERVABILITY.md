# Logs and traces: how to find what went wrong

Every backend event goes through one function, `log_event` in `backend/app/observability.py`. Each line says
**what** happened (`event`), **when** (`ts`, UTC), **for which request** (`trace_id`), **for whom** (`user_id`,
never the email) and **how long** it took (`duration_ms`).

## Find the request behind an error in the app

Errors in the app end with a trace id, for example *"Assistant answer not found. (trace e702e2268925)"*.
The same id is in the `X-Trace-Id` response header of every request (browser dev tools, Network tab).

```bash
grep e702e2268925 var/logs/app.jsonl                     # every line of that request
grep e702e2268925 var/logs/app.jsonl | jq .               # pretty, if jq is installed
grep '"level": "error"' var/logs/app.jsonl | tail -20     # the last errors, of any request
grep '"event": "http.request"' var/logs/app.jsonl | grep '"status": 5' | tail   # recent 5xx
```

Older lines are in `app.jsonl.1` ... `app.jsonl.5` (the file rotates at 5 MB). The terminal running the API
shows the same lines, plus uvicorn's own `INFO: 127.0.0.1 - "GET /path" 200` access lines, which have no trace
id and are not in the file: use the `http.request` lines.

A request produces one `http.request` line (method, **route template** such as `/v1/jobs/{posting_id}`,
status, time, and on a failure `error_code` plus our own `error_message`), plus the events of what it did
(`cv.read`, `extract.cv`, `llm.call`, `cv.upload`...). An unhandled error adds `http.unhandled_error` with the
exception type and the stack (file:line in function); the user sees "Something went wrong. Quote the trace id."

Sample (synthetic):

```json
{"ts": "2026-12-07T20:40:30.419Z", "level": "warning", "event": "agent.approve", "trace_id": "4fa846725bda", "user_id": 1, "duration_ms": 2.0, "ok": false, "error_type": "AppError", "error_code": "not_found", "run_id": 999999}
{"ts": "2026-12-07T20:40:30.421Z", "level": "warning", "event": "http.request", "trace_id": "4fa846725bda", "user_id": 1, "duration_ms": 14.4, "method": "POST", "route": "/v1/agent/approve", "status": 404, "error_code": "not_found", "error_message": "Assistant answer not found."}
```

## Settings

| Key | Default | Meaning |
|---|---|---|
| `LOG_LEVEL` | `INFO` | `DEBUG` also shows `/health` polls |
| `LOG_FORMAT` | `text` | the terminal: `text` (one readable line) or `json`. The file is always JSON Lines |
| `LOG_DIR` | `./var/logs` | folder of `app.jsonl` (git-ignored). Empty = terminal only |

## What is logged, and what never is

| Event | Fields (besides ts, level, trace_id, user_id) |
|---|---|
| `http.request` | method, route, status, duration_ms, error_code, error_message (our own sentence) |
| `http.unhandled_error` | error_type, stack, route |
| `auth.login`, `auth.register` | method (`password`, `google`, `demo_persona`, `demo_guest`), ok, error_code |
| `cv.read` | file_type, size_bytes, pages, text_chars; on a refusal the error_code |
| `cv.upload` | size, type, characters, `redaction_counts` per category, facts_found_count, facts_new_count, document_id |
| `cv.redact_preview` | `redaction_counts` |
| `extract.cv`, `extract.job` | sizes, fact counts per kind / skill counts, ok, error_type |
| `llm.call` | purpose, prompt_name, prompt_version, provider, model, tokens, latency, cache_hit, ok, error (a status, a field path or an error type) |
| `feed.load`, `score.rescore` | filters used (names only), counts at each step, rank mode, time |
| `rerank.apply` | jobs judged, cache hits, failures, whether the usage limit stopped it |
| `profile.update`, `fact.update`, `fact.delete`, `fact.invalid_dates` | names of the changed (or refused) fields, never their values |
| `agent.ask` | run_id, tool names, proposed action type (`update_application:applied`), guards that fired (`blocked`, `stopped`, `fallback`, `unknown_tool`, `claim_guard`), step error types, no_match |
| `agent.approve`, `agent.tool_failed` | run_id, action type, posting_id; tool name, argument names, error type and stack |
| `application.status` | application_id, from_status, to_status |
| `analyze.private`, `intake.read` | sizes, source kind, posting_id, fit label |
| `ingest.started`, `ingest.source`, `ingest.background` | run ids, source, status, `run_counts`, error type |
| `scheduler.start`, `scheduler.daily_ingest` | cron; sources, failed sources, digests, per-user query counts (`queries_count`, `queries_dropped`, `users_with_new`; never the titles) (job lines carry `job=daily_ingest` and their own trace id) |
| `roles.status`, `roles.refresh_llm` | suggestion id, accepted/dismissed, source; candidate and idea counts, whether the LLM fell back. Never the titles |
| `http.outbound` | service (`job_board`, `intake`, `llm:<provider>`, `slack`), host, status, time, error type. Never the path, query or body |
| `ratelimit.hit` | scope, limit |
| `discovery.query`, `discovery.run` | the discovery CLI's counts |
| `app.start`, `app.stop` | env, providers, model, feature switches, log file. No secrets, no URLs |

Plain `logging.getLogger(...)` lines from any module go to the same places with `event: "log"`, the logger
name and the trace id.

**Never logged** (AGENTS.md rule 4): CV text, prompt text, model replies, the assistant's question and answer,
fact values, posting text, file names (they often hold the person's name), emails, phones, passwords, tokens,
API keys, the Slack webhook. The guard inside `log_event` (`safe_fields`) enforces it even when a caller
forgets:

- a field whose name contains `text`, `cv`, `prompt`, `content`, `body`, `question`, `answer`, `quote`,
  `value`, `summary`, `args`, `password`, `token`, `authorization`, `secret`, `key`, `email`, `phone`,
  `address`, `webhook`... is replaced by `[redacted]`, unless the name ends in a metadata word (`_chars`,
  `_count`, `_tokens`, `_version`, `_name`, `_id`, `_type`, `_ms`...). `name`, `display_name` and `filename`
  are always masked;
- every string is scrubbed of emails, phone numbers, JWTs, bearer tokens and `sk-...` keys and cut at 200
  characters;
- an exception's message is logged only for our own error types and network errors; any other exception (a
  `ValueError`, a SQL error with its parameters) is logged by type and stack only. Validation errors give the
  field path and error type, never the input.

`tests/unit/test_observability.py` and `tests/integration/test_request_logging.py` check this, including an
upload of a synthetic CV whose name, email and phone must appear zero times in the log file.

## Adding logging

```python
from backend.app.observability import log_event, timed

log_event("thing.done", count=3)                 # one line
with timed("thing.run", source=name) as log:     # one line with duration_ms, ok, and error_type on failure
    ...
    log["items_count"] = len(items)
```

Log ids, counts, names of fields and types of errors. If a value was written by a person or a model, leave it
out. Work started outside a request (a CLI, a scheduled job) wraps itself in `log_context(job="...")` to get a
trace id; a `ThreadPoolExecutor` task keeps the request's trace id when wrapped in `in_context(fn)`.

## Later: other destinations

`backend/app/metrics.py` is the one sink in use: it counts `http.request`, `ratelimit.hit` and `embed.cache` events
in memory for the admin Monitoring page (`GET /v1/admin/metrics`), so the page needs no second instrumentation.

`add_sink(fn)` sends every redacted record to `fn` too: the place for an OpenTelemetry log exporter, a hosted
log service or sampling (`_emit`). FastAPI 0.165 already creates OpenTelemetry request spans and metrics through
`opentelemetry-api`, but no SDK or exporter is installed in `requirements.txt`, so they go nowhere today.
