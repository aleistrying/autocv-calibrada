# AI use declaration

The course requires us to declare how AI tools were used. One row per meaningful use; keep the
prompt short or link to it. Everyone fills their own rows. Do not paste private data here.

| Date | Who | Tool / model | What it was used for | Files affected | How we verified it | What we changed by hand |
|---|---|---|---|---|---|---|
| 2026-12-02 | _lead_ | coding agent | Day-0 skeleton: backend, ingest, ml, ai, evals, frontend, infra, docs, synthetic fixtures | whole repo (initial commit) | ruff + 66 pytest tests on SQLite and PostgreSQL, eval run, curl checks, Docker compose up, Playwright journey | _TODO after review_ |
| | | | | | | |

## In the product

| Component | Model | Why AI | Human control |
|---|---|---|---|
| CV fact extraction | `LLM_PROVIDER` / `LLM_MODEL` | turns free text into facts | user confirms, edits or removes every fact |
| Job requirement extraction | same | structured requirements for gates | evidence quote shown in the job drawer |
| Assistant | same | answers with tools | tool + why + sources shown; writes need Approve |
| Judge | `JUDGE_PROVIDER` / `JUDGE_MODEL` | second opinion for evaluation only | compared with human labels (Cohen's kappa) |

## Rules we follow

- No real personal data in prompts, logs, fixtures or Git. CVs are redacted before any LLM call;
  `llm_calls` stores metadata only.
- Synthetic data is labelled as synthetic.
- We don't claim a feature works unless a test or a recorded run shows it.
