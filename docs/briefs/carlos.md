# Carlos — backend, database, auth

Read `docs/briefs/00-everyone.md` first.

**You own:** `backend/app/` (except `routers/admin.py`, `routers/evals.py` and `routers/agent.py`),
`backend/alembic/`, and the shared contracts `backend/app/models.py` and `backend/app/schemas.py`. Every
change to those two files goes through you. Merge contract PRs first so others aren't blocked.

**Why it matters:** the course grades a backend API with validation and clear errors, a database
schema you can explain, `/health`, and the whole product working together. You're the spine.

## Phase 1 work, in order
1. **Auth for real** (PR 1). The skeleton has demo login and Google ID-token verification. Make it
   solid: Alejandro creates the Google OAuth client ID (authorized JS origin `http://localhost:5173`,
   plus the deployed URL later) and shares it. Users are created on first Google sign-in, and the JWT
   expires after 12 h. The demo login is only available when `DEMO_LOGIN=true`. Tests: expired token → 401, wrong
   audience → 401, B can't read A's anything.
2. **CV upload hardening** (PR 2). Check the file type by its magic bytes; limits are 10 MiB and 20 pages. A
   corrupt, blank, or scanned-without-text file gets a clear message and is never silently truncated.
   The original goes into the file store (`FILE_STORE_DIR/<user_id>/<sha256>`, swappable for S3 later),
   and the facts reference it. Redaction happens in `ai/redact.py` before Brayan's extractor runs.
3. **Profile and preferences** (PR 3): confirm/edit/remove facts, `valid_until` expiry, hard vs nice-to-have per
   constraint, a profile hash so match caches invalidate when facts change.
4. **Feed assembly** (PR 4): filters, sort, cap, never pad, FAIL hidden unless `include_blocked`,
   UNKNOWN shown with "Needs your answer"; cache `matches` by (user, posting, scorer_version,
   profile_hash). Calls Lili's `ml.score.score()`. Keep it fast: score on ingest and on profile change,
   not on every page load.
5. **Private analysis** (PR 5): `POST /v1/analyze` stores scope=private with an owner. Prove with tests that it
   never appears in another user's feed, in RAG for another user, or in training data.
6. **Applications + feedback** (PR 6): validated transitions with events, deadlines list, 👍/👎
   feedback endpoint.
7. **Schema diagram** (`docs/diagrams/schema.md`, mermaid `erDiagram`) and your README section:
   data model + "one way this product could mislead a user, and what we built against it".

The stretch goal (a tailored one-page CV PDF from confirmed facts) is **Deferred to Phase 2** (`docs/PLAN.md`).

## Due Tue Dec 8: your part of the final presentation

Your GitHub issue lists it: at least 2 merged PRs of your own from `feat/<area>-<thing>` branches, a short
write-up of what you built, and answers to the hardest-problem questions. The contributions slide is checked
against the Git history, so only merged work counts. Issue: **#48**.

## Tests you own (aim for 8+)
Tenant isolation across applications, facts, CVs and private analyses; upload limits; expired fact excluded;
invalid status transition → 422; feed not padded; private posting isolation; auth failures; `/health`.

## Phase 2+ (after Dec 10)
Application state machine for auto-apply (needs input → awaiting approval → submitted/uncertain), approval
records bound to the exact form, reusable answers stored as facts, email/status events.

## You present
Backend and data model, privacy and harm (risk slide). In Q&A, be ready to explain: how tenant isolation works,
why raw CVs are stored separately from facts, what happens on bad input.
