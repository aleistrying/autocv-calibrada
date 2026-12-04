# AI use declaration

The course requires us to declare how AI tools were used. One row per meaningful use; keep the
prompt short or link to it. Everyone fills their own rows. Do not paste private data here.

| Date | Who | Tool / model | What it was used for | Files affected | How we verified it | What we changed by hand |
|---|---|---|---|---|---|---|
| 2026-12-02 | _lead_ | coding agent | Day-0 skeleton: backend, ingest, ml, ai, evals, frontend, infra, docs, synthetic fixtures | whole repo (initial commit) | ruff + 66 pytest tests on SQLite and PostgreSQL, eval run, curl checks, Docker compose up, Playwright journey | _TODO after review_ |
| 2026-12-03 | Lili | ChatGPT | Design synthetic candidate profiles covering 10 professions, including career changers and near-match cases. | `data/labels/generate_profiles.py`, `users.jsonl`, `facts.jsonl`, `cvs/` | Validated 50 unique profiles, balanced professional categories, 475 facts and 50 synthetic CVs. Verified evidence quotes against generated CVs. | Implemented profile specifications and generation functions locally. |
| 2026-12-03 | Lili | ChatGPT | Develop a reproducible sampling strategy for candidate-posting pairs without using model scores or relevance predictions. | `data/labels/generate_pairs.py`, `pairs_unlabelled.csv` | Validated 400 unique pairs, eight postings per candidate, 100 pairs per sampling category and coverage of all 37 non-duplicate postings. | Implemented the sampling logic and executed validation checks locally. |
| 2026-12-03 | Lili | ChatGPT | Develop blind annotation assignment logic and individual evaluation sheets. | `data/labels/generate_annotation_sheets.py` | Validated 480 assignments, 96 per annotator, 320 single-labelled pairs and 80 pairs assigned to two annotators. | Selected the final annotation workload, implemented the script and verified the generated CSV files. |
| 2026-12-03 | Lili | ChatGPT | Refine the human annotation rubric, review implementation and troubleshoot Ruff import-order errors. | `data/labels/README.md`, `data/labels/generate_*.py` | Ruff passed across the repository and all 66 existing pytest tests passed in 30.26 seconds. | Updated the documentation, applied Ruff import corrections and executed the test suite locally. |

**Human annotation independence:** AI assistance was used to design synthetic profiles, generate evaluation pairs, prepare annotation sheets and refine the annotation rubric. No LLM-generated relevance labels, scorer outputs or automated predictions were used to assign human relevance labels. Final annotations must be completed independently by team members.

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
