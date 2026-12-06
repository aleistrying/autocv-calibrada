# Contributions slide: data

Pulled on **2026-12-06** (Sunday, about 17:30 UTC, after PR #16 was merged; `main` at `a116afa`).
Regenerate on **Wed Dec 9** with the commands at the end before the slide goes into the deck.

GitHub logins map to first names: `aleistrying` = Alejandro, `ddavidestebann` = David,
`liliperezc` = Lili, `ingepsicomaster` = Carlos, `brayanroncancio12` = Brayan. Git author names map the
same way (the commit author name is the person's own `git config user.name`).

## Summary

| Person | Merged PRs | Lines + / − (merged PRs) | Commits on `main` (no merges) | Main areas | `AI_USE.md` rows |
|---|---|---|---|---|---|
| Alejandro | 9 | +2,399 / −158 | 15 (+ 21 merge commits) | ingest, evals + CI, docs, plan, Day-0 skeleton | 6 (+1 row labelled `_lead_`) |
| Lili | 2 | +6,633 / −113 | 4 (+ 1 merge commit) | `ml/` (taxonomy, gates), `data/labels/`, `data/taxonomy/` | 10 |
| David | 4 | +827 / −218 | 5 | `frontend/`, `tests/e2e/`, `docs/screenshots/` | 4 |
| Carlos | 0 | 0 / 0 | 0 | none yet | 0 |
| Brayan | 0 | 0 / 0 | 0 | none yet | 0 |

**As of 2026-12-06, Carlos and Brayan have no merged PRs, no open PRs and no commits on `main`.**

Notes on the numbers:
- Lines come from GitHub's `additions`/`deletions` per merged PR. Lili's total is mostly generated data
  files (synthetic profiles, CVs, pairs and the taxonomy CSV), not hand-written code.
- The Day-0 skeleton (commits pushed on 2026-12-03, not through a PR) is not
  in the PR line totals; it shows only in the commit count.
- Merge commits are counted apart: they record who clicked Merge, not who wrote the change.
- The `AI_USE.md` counts include the row added in this branch (Alejandro, 2026-12-06). The `_lead_` row
  (2026-12-02, the skeleton) is the lead's but is not yet written with a name.

## Merged PRs per person

**Alejandro** (`aleistrying`), 9 PRs
- #1 evals: groundedness, faithfulness, precision/recall and a baseline experiment registry (+909 / −27)
- #2 docs: interactive pan/zoom architecture diagram (+708 / −0)
- #4 plan: weighted formula is the Phase 1 ranker; learned ranker moves to Phase 2 (+74 / −38)
- #10 ingest: 15 verified live boards, stricter Canada filter, raw payload archive and replay (+270 / −25)
- #11 ingest: salary parser and work-mode fallback (+134 / −35)
- #12 ingest: daily job with failure alert and a digest of new matches only (+166 / −12)
- #14 CI: run every eval suite in CI and fail on a crashed suite (+94 / −8)
- #15 CI: migrate first and check every eval run reaches the `eval_runs` table (+12 / −0)
- #16 README: team, evaluation baseline, live job data, ingest limits (+32 / −13)
- Also closed without merging: #3.

**Lili** (`liliperezc`), 2 PRs
- #5 ml: synthetic profiles and blind human annotation dataset (+4,306 / −4)
- #13 ml: expand skill taxonomy and improve eligibility gates (+2,327 / −109)

**David** (`ddavidestebann`), 4 PRs
- #6 frontend: toasts, retry states and mobile nav for login and shell (+118 / −31)
- #7 frontend: richer radar cards, retry and empty states, drawer feedback (+189 / −56)
- #8 frontend: private result card, character counter and retry on Check a job (+67 / −23)
- #9 frontend: Profile and Applications: CV upload, fact review, hard/nice toggles, skill gaps, deadlines (+453 / −108)

**Carlos** (`ingepsicomaster`): no merged PRs as of 2026-12-06.

**Brayan** (`brayanroncancio12`): no merged PRs as of 2026-12-06.

## Commits on `main` by day (no merges)

| Person | Dec 3 | Dec 4 | Dec 5 | Dec 6 |
|---|---|---|---|---|
| Alejandro | 8 | 0 | 0 | 7 |
| Lili | 1 | 0 | 1 | 2 |
| David | 0 | 1 | 3 | 1 |

## Regenerate (Dec 9)

Run from the repo root after `git fetch origin`.

```bash
# merged PRs, raw
gh pr list --state merged --limit 100 --json number,title,author,mergedAt,additions,deletions

# merged PRs per login: count and lines
gh pr list --state merged --limit 100 --json number,author,additions,deletions \
  -q 'group_by(.author.login)[] | "\(.[0].author.login) prs=\(length) +\([.[].additions]|add) -\([.[].deletions]|add)"'

# one person's PRs (the brief's command)
gh pr list --state merged --author <login> --limit 100 --json number,title,additions,deletions

# areas a PR touched (top-level folders)
gh pr view <number> --json files -q '[.files[].path | split("/")[0]] | unique | join(",")'

# open PRs (to check who has work in flight)
gh pr list --state open --json number,title,author

# commits on main by author and day, as the brief asks; then without merge commits
git log origin/main --format='%an|%ad' --date=short | sort | uniq -c
git log origin/main --no-merges --format='%an|%ad' --date=short | sort | uniq -c

# AI_USE.md rows per person (column 2 of the usage table)
awk -F'|' '/^\| 2026/{gsub(/ /,"",$3); print $3}' AI_USE.md | sort | uniq -c
```

When copying the output into the slide, use first names only (the mapping above); no emails and no
other personal details.
