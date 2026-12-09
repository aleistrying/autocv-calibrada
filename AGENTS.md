# Instructions for every coding agent in this repo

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
6. **Evidence.** GitHub Actions is paused (the Actions minutes budget); local runs are the only gate. Run `python scripts/dev.py test` before every push and before saying something works, and paste the real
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
