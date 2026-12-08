# Carlos: what is still pending (as of Mon Dec 7)

Read `docs/briefs/carlos.md` first (your area and files). Almost everything in your brief is in `main`; this
page lists what is left, how to prove it, and what was done for you so you can review it.

## 1. Deadlines

| When | What | Where |
|---|---|---|
| **Tue Dec 8** | Post the short write-up and the 5 hardest-problem answers (issue #48 was closed with none of its boxes ticked; reopen it or comment on it) | issue #48 |
| **Tue Dec 8** | Your "What broke" card and context dump (paste the prompt from the issue into your own session) | issue #62 |
| Tue Dec 8 | Rehearsal #1 | group chat |
| Wed Dec 9 | Fixes only. Rehearsal #2. D2L submission at 11:59 pm (team target 18:00) | `docs/PLAN.md` §2 |
| **Thu Dec 10** | You present: backend and data model, privacy and harm (risk slide) | `docs/briefs/carlos.md`, "You present" |

## 2. Done so far (from the Git history)

Yours (merged):
- **PR #66** `feat/backend-auth`: expired token, wrong secret, deleted user, 12-hour session, wrong Google
  audience, unverified email, demo login switched off, user B can't edit or list user A's facts
  (`tests/integration/test_auth.py`).
- **PR #72** `fix/backend-analyze-unique-source-id`: a repeated paste of the same job no longer returns 500.
- CV upload limits, commit `607ba37` on `feat/backend-cv-upload-hardening`: corrupt, blank, over-20-page and
  too-long CVs get a clear error instead of being cut (`tests/integration/test_cv_upload_limits.py`). It reached
  `main` through the merge of #75, **not through a PR of yours**, so the Team slide shows it as a commit.
- **PR #93** (open): your `AI_USE.md` line for the CV limits. Needs a review and a merge.

In your area from the skeleton or by others (not yours to claim): feed assembly, match cache, private
analysis, applications and feedback endpoints (Day-0 skeleton, Alejandro); demo login off by default and the
JWT secret check (#79, Alejandro); facts grouped and dated, preferences onboarding (#67, Alejandro).

Done for you on Dec 7 by Alejandro's agent, **pushed, PRs not opened yet** (review them):

| Branch | What | Brief item |
|---|---|---|
| `docs/backend-schema-diagram` | `docs/diagrams/schema.md`: mermaid `erDiagram` of all 16 tables and how to read it; a short "Data model" section in the README | 7 |
| `feat/backend-cache-feedback-tests` | 6 tests: an unchanged profile is not rescored; a fact edit or a preference change changes the profile hash and the next feed rescores; feedback is stored for the caller; feedback on another user's private job or answer is 404; a value other than ±1 is 422 | 3, 4, 6 (tests) |

## 3. Pending list (in priority order)

**C1. Merge #93** (your AI_USE line). Done when it is merged. Prove: `gh pr view 93`.

**C2. Review the two branches in section 2.** You will be asked about the schema in the Q&A: read
`docs/diagrams/schema.md` until you can explain each table and the three "how to read it" points without notes.

**C3. Facts don't point at their CV** (`docs/KNOWN_ISSUES.md`, "Facts do not point at the CV they came from").
Your brief says the facts reference the stored original; today a fact has `source = cv` and its quote only, and
there is no endpoint to delete an uploaded CV.
- Smallest fix: a nullable `facts.cv_document_id` (models.py + an Alembic migration + `docs/CONTRACTS.md` in the
  same PR, additive), set in `services/profile.py:upload_cv`. Or say in the README that the quote is the link,
  and keep it for Phase 2.
- Done when: either the column exists with a test that an uploaded CV's facts carry its id, or the README says
  why not. Prove: `python scripts/dev.py test`.

**C4. One more PR of your own, if you want the CV limits to show as a PR.** C3 is a good size for it.

**C5. Small brief mismatches to know for the Q&A** (no change needed unless you decide otherwise):
- An invalid application transition returns **409** `invalid_transition` (the brief said 422); tested in
  `tests/integration/test_isolation_agent.py::test_application_transitions_are_validated`.
- The CV upload limit is **20 MiB** (`MAX_CV_UPLOAD_BYTES`, raised for design-heavy CVs in #80); pasted-job
  files stay at 10 MiB, and both have the 20-page limit.

Phase 2 (not now): the auto-apply state machine, approval records bound to the exact form, reusable answers as
facts, email status events.

## 4. Only you can do these

- The write-up and the 5 hardest-problem answers on #48, and the context dump on #62, from your own session.
- Your slide and speaking part (backend, data model, the risk slide), the rehearsals.
- Reviewing Lili's PRs (review ring: Alejandro → Carlos → Lili).
