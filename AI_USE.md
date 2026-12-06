# AI use declaration

The course requires us to declare how AI tools were used. One row per meaningful use; keep the
prompt short or link to it. Everyone fills their own rows. Do not paste private data here.

| Date | Who | Tool / model | What it was used for | Files affected | How we verified it | What we changed by hand |
|---|---|---|---|---|---|---|
| 2026-12-02 | _lead_ | coding agent | Day-0 skeleton: backend, ingest, ml, ai, evals, frontend, infra, docs, synthetic fixtures | whole repo (initial commit) | ruff + 66 pytest tests on SQLite and PostgreSQL, eval run, curl checks, Docker compose up, Playwright journey | _TODO after review_ |
| 2026-12-05 | Lili | ChatGPT | Skill taxonomy expansion, alias suggestions and normalization strategy | `data/taxonomy/skills.csv`, `ml/taxonomy.py` | Verified 300 canonical skills, 684 searchable terms, zero alias collisions and 41 passing taxonomy tests | Updated taxonomy entries, resolved alias conflicts and implemented normalization rules |
| 2026-12-05 | Lili | ChatGPT | Education and professional licence normalization | `ml/qualifications.py`, `tests/unit/test_qualifications.py` | 84 passing qualification tests and 13/13 fixture licence requirements recognized | Added qualification mappings and missing fixture-specific licence aliases |
| 2026-12-05 | Lili | ChatGPT | Hard gate implementation and conservative handling of unknown requirements | `ml/gates.py`, `tests/unit/test_gates.py` | 175 passing gate tests covering individual gates, combined eligibility and posting lifecycle | Implemented and reviewed gate logic, evidence handling and PASS/FAIL/UNKNOWN decisions |
| 2026-12-05 | Lili | ChatGPT | Regression test design, debugging and troubleshooting | `tests/unit/test_taxonomy.py`, `tests/unit/test_qualifications.py`, `tests/unit/test_gates.py` | Ruff passed and the full regression suite passed 373 tests | Added parametrized tests, corrected imports and resolved test collection errors |
| 2026-12-05 | Lili | ChatGPT | Interpretation of X01 results, baseline comparison and regression identification | `evals/history/runs.jsonl`, `evals/reports/X01.md` | Executed local evaluations and verified matching dataset hashes and recorded metrics | Ran experiments, preserved baseline results and reviewed performance changes and limitations |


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
