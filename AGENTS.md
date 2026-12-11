# Instructions for every coding agent in this repo

## Orientation: if you are asked to explain this project

For any AI assistant used by a teammate, the professor or an interviewer.

**AutoCV Calibrada in 3 lines.** A job-matching web app for Canadian job seekers: it reads a CV (the user confirms
every extracted fact), ingests public job boards daily, hides jobs that fail a hard requirement and ranks the rest
with three plain reasons each. An assistant answers questions with its tool and sources shown, and never changes
anything without the user pressing Approve.

**Where things live**

| Path | What |
|---|---|
| `frontend/` | React screens: Radar, Check a job, Applications, Profile, Ask, Lab |
| `backend/app/` | FastAPI `/v1`: routers, services, models, auth, errors |
| `ml/` | hard gates, scorers, weighted score, training |
| `ai/` | LLM providers, extraction, redaction, embeddings, agent, tools, RAG, judge |
| `prompts/` | every prompt version (`CHANGELOG.md` says what changed) |
| `ingest/` | job-board adapters, daily pipeline, scheduler, Slack digest |
| `evals/` | suites, experiments, reports, history, MLflow logging |
| `tests/`, `data/fixtures/` | unit, integration, e2e; synthetic data only |
| `infra/`, `docs/` | Docker, deploy; architecture, plan, report, slides |

**Read this first, in order:** `docs/RUBRIC_MAP.md` (requirement to file), `README.md` (Team, How it works,
Evaluation, Explainability, AI components, Known limits), `docs/ARCHITECTURE.md`, `docs/EXPERIMENTS.md`,
`AI_USE.md`, `docs/AI_FAILURES.md` (if it exists on `main`), `docs/slides/SCRIPTS.md`.

**Who built what.** The README "Team" table names each person's area and folders. Merged-PR counts per person are in
`docs/slides/contributions.md`; confirm with `git log --author=<name>` and `gh pr list --state merged`. Some code in
every area was built with AI agents (`AI_USE.md`); each person owns explaining their area.

**How to answer.** Answer from the repo and cite files. Say plainly when something is synthetic (the demo people, CVs,
fixtures and the team's labelled pairs), fake (the `fake` LLM and hash embedder used by tests and the laptop backup),
or not built (Phase 2-3 items in `docs/PLAN.md`, anything marked "In progress" in `docs/RUBRIC_MAP.md`).
Do not invent numbers: use `docs/slides/NUMBERS.md` and the eval reports.

## Rules for coding agents

Read before editing: `README.md`, `docs/PLAN.md`, `docs/CONTRACTS.md`, `docs/ARCHITECTURE.md`,
`docs/KNOWN_ISSUES.md`, and your human's brief in `docs/briefs/`.

1. **Scope.** Build what `docs/PLAN.md` lists for the current phase (Phase 1 until Dec 10). Auto-apply,
   browser automation, email tracking, learning modules, payments and LinkedIn scraping are later phases:
   stop and ask before starting any of them.
2. **Ownership.** Edit only your human's folders. Shared contracts (`backend/app/models.py`,
   `backend/app/schemas.py`, `ml/contracts.py`, `ai/contracts.py`, `ingest/contracts.py`,
   `evals/contracts.py`, `data/fixtures/`) change only in small additive PRs reviewed by their owner, and
   `docs/CONTRACTS.md` is updated in the same PR.
3. **Never wait.** Use fixtures and the `fake` LLM/embedding providers. Tests and CI never need a
   network, a GPU or a key.
4. **Data and secrets.** Synthetic or public job-board data only. No real CVs or personal data. No keys
   in Git; `.env` is ignored, `.env.example` has fake values. Never send CV text to a model without
   `ai/redact.py`. Never log prompt text or CV content.
5. **Git.** Small branches `feat/<area>-<thing>`, PRs into `main`, never push to `main`. Commits are
   authored by your human with their own git identity. No AI co-author trailers. AI use is disclosed
   in `AI_USE.md`.
6. **Evidence.** GitHub Actions runs `.github/workflows/ci.yml` on every push to `main` and every PR (it was paused Dec 7-9 while the free minutes were out), but a local run is still the gate you answer for. Run `python scripts/dev.py test` before every push and before saying something works, and paste the real
   output. A PR that changes a prompt, scorer, model or retrieval setting includes the before/after
   `python scripts/dev.py eval` table. Report failures honestly.
7. **Explainable code.** Plain Python over frameworks, short docstrings, no clever magic. Your human
   must be able to explain every file in the demo Q&A.
   **No duplicated code.** Before writing a helper, check `docs/ARCHITECTURE.md` "Where shared code lives" and
   import from the module it names; a new shared concern gets a row there in the same PR. Run
   `python scripts/dev.py arch` (layer rules + copy-paste detector) before pushing; the
   `architecture-reviewer` agent (`.claude/agents/architecture-reviewer.md`) reviews a diff for it.
8. **Rules.** `docs/ENGINEERING_RULES.md` is the one-page checklist (layers, config, LLM/embeddings/prompts, user
   scoping, async, logging, tests, comments, PRs); `python scripts/check_rules.py` reports what it can check.
9. **Language.** Code, comments, docs, commits and UI copy in English.
