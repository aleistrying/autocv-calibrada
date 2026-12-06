# AI use declaration

The course requires us to declare how AI tools were used. One row per meaningful use; keep the
prompt short or link to it. Everyone fills their own rows. Do not paste private data here.

| Date       | Who      | Tool / model             | What it was used for                                                                      | Files affected                                              | How we verified it                                                                                                                                                                                                                                                                                             | What we changed by hand |
| ---------- | -------- | ------------------------ | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------- |
| 2026-12-02 | _lead_ | coding agent             | Day-0 skeleton: backend, ingest, ml, ai, evals, frontend, infra, docs, synthetic fixtures | whole repo (initial commit)                                 | ruff + 66 pytest tests on SQLite and PostgreSQL, eval run, curl checks, Docker compose up, Playwright journey                                                                                                                                                                                                  | _TODO after review_   |
| 2026-12-04 | David    | Claude Code (Haiku 5.5)  | Login and shell polish: toasts, retry states, mobile nav, e2e button rename               | frontend/src/, tests/e2e/journey.spec.ts, docs/screenshots/ | Automated: npm run lint, typecheck and build passed; pytest 66 passed; Playwright e2e 2 passed (desktop and mobile-360). <br />Manual: API checked through the UI: Radar filters, saving a job and its notes in Applications, assistant chat , ranking and similarity of postings, LLM reading an uploaded CV. | [None]                  |
| 2026-12-05 | David    | Claude Code (Sonnet 5.5) | Radar: card details, retry and empty states, drawer feedback, e2e tests                   | frontend/src/, tests/e2e/radar.spec.ts, docs/screenshots/   | npm run lint, typecheck and build passed; Playwright e2e 6 passed (desktop and mobile-360)                                                                                                                                                                                                                     | [None]                  |
|            |          |                          |                                                                                           |                                                             |                                                                                                                                                                                                                                                                                                                |                         |

## In the product

| Component                  | Model                                | Why AI                             | Human control                                   |
| -------------------------- | ------------------------------------ | ---------------------------------- | ----------------------------------------------- |
| CV fact extraction         | `LLM_PROVIDER` / `LLM_MODEL`     | turns free text into facts         | user confirms, edits or removes every fact      |
| Job requirement extraction | same                                 | structured requirements for gates  | evidence quote shown in the job drawer          |
| Assistant                  | same                                 | answers with tools                 | tool + why + sources shown; writes need Approve |
| Judge                      | `JUDGE_PROVIDER` / `JUDGE_MODEL` | second opinion for evaluation only | compared with human labels (Cohen's kappa)      |

## Rules we follow

- No real personal data in prompts, logs, fixtures or Git. CVs are redacted before any LLM call;
  `llm_calls` stores metadata only.
- Synthetic data is labelled as synthetic.
- We don't claim a feature works unless a test or a recorded run shows it.
