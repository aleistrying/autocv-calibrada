# Contributions slide: data

Pulled on **2026-12-08** (`main` at `4c43bec`, after #156), as of Dec 8; final recount Dec 9. This is the data behind slide 13 (Team) of the
13-slide deck ([`docs/slides/deck.html`](https://github.com/aleistrying/autocv-calibrada/blob/docs/slides-deck/docs/slides/deck.html), on the `docs/slides-deck` branch): on screen each card shows only a person's name, role and 2-3 plain-language things
they built; the PR numbers below go into the speaker notes, not on the slide.
Regenerate with the commands at the end before submission (Wed Dec 9): the course checks this slide against
the Git history, so only merged PRs count.

GitHub logins map to first names: `aleistrying` = Alejandro, `ddavidestebann` = David,
`liliperezc` = Lili, `ingepsicomaster` = Carlos, `brayanroncancio12` = Brayan. Git author names map the
same way (the commit author name is the person's own `git config user.name`).

## Summary

| Person | Merged PRs | Lines + / − (merged PRs) | Commits on `main` (no merges) | Main areas | `AI_USE.md` rows |
|---|---|---|---|---|---|
| Alejandro | 121 | +51,839 / −5,487 | 288 (+ 290 merge commits) | ingest, evals + CI + MLflow, LLM layer (providers, extraction, redaction), AI re-rank, agent work taken over, docs and plan, the deck | 102 (incl. 1 row labelled `_lead_`) |
| Lili | 4 | +10,892 / −161 | 8 (+ 1 merge commit) | `ml/` (taxonomy, gates, scorer correctness), `data/labels/`, `data/taxonomy/`, the human-labelled evaluation and calibration (#145) | 23 |
| David | 9 | +1,440 / −273 | 11 (+ 8 merge commits) | `frontend/`, `tests/e2e/`, `docs/screenshots/`, CI dependency pin, usability results | 9 |
| Carlos | 9 | +353 / −4 | 13 (+ 2 merge commits) | backend tests (auth and tenants, feed filters, application events), repeat-paste fix, schema diagram, `AI_USE.md` entries | 7 |
| Brayan | 3 | +268 / −49 | 3 (+ 1 merge commit) | AI assistant: agent_system v4, no-match floor (X06), slides 7-8 | 2 |

Notes on the numbers:
- Lines come from GitHub's `additions`/`deletions` per merged PR. Lili's total is mostly generated data
  files (synthetic profiles, CVs, pairs and the taxonomy CSV), not hand-written code.
- Merge commits are counted apart: they record who clicked Merge (or merged `main` into a branch), not who
  wrote the change.
- Four commits reached `main` without a PR (`git log --first-parent --no-merges origin/main`): two by Carlos,
  each pushed with a merge of `main` (607ba37, long CVs refused with 422, Dec 6; 5897306, fact dates that end
  before they start, Dec 7), and two by Alejandro on Dec 3 right after the Day-0 skeleton (f2e1c03, 78c27a0).
  So Carlos's commit count is higher than his PR count.
- **Taken-over items.** Some of Brayan's first AI items (`docs/briefs/brayan.md`) were done by the lead while
  Brayan did not have access to the repo yet: providers (#20), extraction v1 to v3 (#24), agent safety (#23,
  #26), the 18-question agent eval (#19) and the agent routing fix (#21). Each PR body says which item it
  covers. Since Dec 6 (#41) Brayan's area is the assistant plus AI validation and metrics; the LLM layer is
  the lead's. #102 and #103 (the approve guard and agent v4 on Haiku) are Alejandro's.

## Merged PRs per person

**Alejandro** (`aleistrying`), 121 PRs
- #1 feat(evals): groundedness, faithfulness, precision/recall and a baseline experiment registry (+909 / −27)
- #2 docs: interactive pan/zoom architecture diagram (+708 / −0)
- #4 plan: weighted formula is the Phase 1 ranker; learned ranker moves to Phase 2 (+74 / −38)
- #10 feat(ingest): 15 verified live boards, stricter Canada filter, raw payload archive and replay (+270 / −25)
- #11 fix(ingest): salary parser needs a currency mark and prefers the Canadian range; work-mode fallback (+134 / −35)
- #12 feat(ingest): daily job with failure alert and a digest of new matches only (+166 / −12)
- #14 ci(evals): run every eval suite in CI and fail on a crashed suite (+94 / −8)
- #15 ci(evals): migrate first and check every eval run reaches the eval_runs table (+12 / −0)
- #16 docs(readme): team, evaluation baseline, live job data, ingest limits (+32 / −13)
- #17 docs(ui): UI principles page and a WCAG contrast audit of the frontend tokens (+299 / −0)
- #18 docs(slides): 12-slide outline and contributions data (+407 / −0)
- #19 feat(evals): agent eval grows to 18 questions with per-tool accuracy (+167 / −42)
- #20 feat(ai): LLM_CACHE switch, safer provider errors, offline provider tests (+306 / −13)
- #21 feat(ai): agent_system v2 fixes the pay and study routing; skill_gaps quotes the line that names the gap (+461 / −29)
- #22 fix(ui): frontend contrast and small a11y defects through tokens; UI audit report (+158 / −31)
- #23 fix(ai): agent hardening: safe answer on provider errors, tag-safe tool names, no arg values in logs; 26 safety tests (+347 / −3)
- #24 feat(ai): extraction prompts v2/v3 (null when unknown, evidence quotes, few-shot); 10 postings + 5 CVs eval; fix content-hash reuse (+1,086 / −45)
- #25 feat(ingest): local postings source from a JSONL file outside the repo (off by default) (+169 / −0)
- #26 feat(ai): agent_system v3: real tag names, answer from sources when steps run out, write guard needs the job and status (+418 / −19)
- #27 fix(ai): ollama provider uses the native API with num_ctx so long prompts are not silently cut at 4096 tokens (+80 / −10)
- #28 docs(plan): career-switch mode, chat fact memory, profiles for others, career-path research agent (+26 / −0)
- #29 docs(plan): student-status gate, timed availability, fact freshness, employer verification, closed-job checker (Phase 2) (+64 / −0)
- #30 fix(ml): scoring realism: experience gate, soft skills unscored, old-but-open not blocked, level-weighted coverage (+495 / −49)
- #31 docs(plan): target seniority preference (Phase 2), a fit penalty and never a gate (+9 / −0)
- #32 docs(slides): outline and contributions updated with #21–#31; real-model placeholders (+185 / −54)
- #33 feat(ai): openai_compat can omit response_format and temperature (works with Anthropic's endpoint) (+33 / −4)
- #34 fix(extraction,gates): years lines keep skills, seniority role words, cv_extract v4 (+240 / −29)
- #35 feat(ingest): Block Kit Slack digest with coloured job cards, fit bar and Open button (+109 / −5)
- #36 feat(evals): human agreement eval and opinion regression tests (+444 / −0)
- #37 feat(evals): X19 cache experiment, cache-hit tracing and richer MLflow params (+393 / −18)
- #38 docs: README course sections, workflow diagram and current free hosting limits (+180 / −104)
- #39 docs(plan): skills or direction, one onboarding choice (Phase 2) (+25 / −0)
- #40 fix(gates,extraction): degree rules as a documented matrix; pursuing/preferred/equivalent no longer block (+537 / −56)
- #41 docs(team): Brayan owns the assistant plus AI validation and metrics; interest chip sources (+101 / −56)
- #42 fix(evals): agreement eval reads half-point ratings and real sheets (+69 / −13)
- #43 feat(ml): graded preferences: title similarity and salary curve (+244 / −12)
- #44 feat(evals): model comparison and MLflow logging for every eval (+675 / −51)
- #50 feat(frontend): UI/UX pass: theme, SVG icons, less text, demo-ready screens (+1,636 / −588)
- #52 docs: sync every doc with main (#32–#50), status per plan item, metrics glossary (+528 / −249)
- #53 feat(evals): 23 prompt-injection cases and macro-F1 / class reports for imbalanced labels (+635 / −19)
- #54 feat(ingest): retry timed-out extractions once in the same run (+287 / −19)
- #56 feat(frontend): restore #51 assistant details on the redesign (+118 / −64)
- #57 fix(ai): real-model findings - judge context, skill-gap eval, cv_extract.v5, threshold sweep (+899 / −45)
- #59 fix(ai): send think:false to Ollama so Qwen3 stops reasoning; qwen3:4b is viable locally (+142 / −6)
- #61 feat(frontend): first-run tour and new-user quick wins on the redesign (+410 / −18)
- #63 feat(frontend): Radar filter chips, cleaner job drawer, dev mode gated in the API (+1,007 / −253)
- #64 feat(infra): demo-day EC2 script, free public test on Render + Neon, private-access switches, Phase 3 plan (+1,098 / −12)
- #65 feat(frontend): Check a job takes a link, a file or any text, with no title or company to type (+1,759 / −58)
- #67 feat(profile): sorted, dated facts and a prefilled preferences onboarding (+2,558 / −231)
- #68 feat(frontend): Lab as a dev-mode header button next to Ask, not a nav item (+46 / −23)
- #69 feat(data): cross-profession posting dataset, 10 synthetic personas and a crossdomain eval (+1,331 / −6)
- #70 feat(ml): Strong needs proof on skills, phrase must-haves count, degree setting, grid search (+1,208 / −108)
- #71 docs(evals): real-model results from the Dec 6 re-run; i11 no longer flags a refusal (+86 / −1)
- #73 fix(ml): eight causes of a near-empty Radar for a real profile; cv_extract v6 (+457 / −30)
- #74 feat(ingest): Ashby and SmartRecruiters adapters, 84 more Canadian boards (off by default) (+975 / −23)
- #75 feat(ml): direction fit from target titles and focus, current-student status, seniority caps (+724 / −53)
- #77 feat(ai): opt-in AI re-rank of the Radar's top jobs (beta, off by default) (+996 / −11)
- #78 fix(frontend): UX review loop — empty Radar explains why, CV city, onboarding once per account, amber 'lower' reasons (+487 / −86)
- #79 fix(backend): allowlisted link intake pinned to the checked IP, demo login off by default, JWT secret check, otel pin (+647 / −174)
- #80 feat(ai): redact names, profile links, intl phones, DOB and IDs; CV privacy preview endpoint and CLI (+771 / −28)
- #82 feat: professional two-column login with email sign-in, "New user (demo)" first run, About page (+1,454 / −116)
- #83 docs(briefs): what is still pending for Brayan, and a loop for his agents (+140 / −1)
- #84 fix(frontend): UX leftovers — clear Strong fit, Profile colour and one title per level, CV picker, AI-view preview, tour per account (+774 / −99)
- #85 feat(infra): one-command local Postgres + pgvector (dev.py up-pg) (+55 / −1)
- #86 fix(frontend): signing out no longer leaves the login card on "Loading…" forever (+19 / −2)
- #87 feat(ingest): company discovery experiment (role + area → employers → ATS/careers → postings), CLI only (+2,188 / −0)
- #90 feat(ai): job_extract v4 and an opt-in wide scope for the AI re-rank (+526 / −22)
- #91 feat(ingest): opt-in headless Chromium fallback for JavaScript career sites (+1,071 / −37)
- #94 feat(ml): relocation preference (open to moving, or only to listed places) (+501 / −19)
- #95 fix(frontend): Google sign-in button follows dark mode and spans the form column (+35 / −7)
- #96 feat(ml): stop-word switch for lexical scorers (X02) and per-variant comparison fix (+203 / −7)
- #97 feat(evals): matching suite reads the team's adjudicated labels with a posting-disjoint dev/test split (+235 / −15)
- #98 test(backend): feed rescoring and feedback privacy rules (+79 / −0)
- #99 docs: schema diagram and README data model section (+199 / −0)
- #100 docs: example predictions and where explanations can mislead (+40 / −0)
- #101 docs: pending lists for Lili and Carlos (+169 / −1)
- #102 feat(ai): never claim a proposed change is made (i13); v4 meets the Haiku groundedness targets (+180 / −3)
- #103 feat(ai): a question about a status never proposes a change (i24) (+141 / −10)
- #104 docs: David's pending list, with who built each brief item (+139 / −4)
- #105 test(frontend): screens spec that regenerates the README screenshots; fix the tour spec (+128 / −4)
- #106 docs: GitHub Actions paused; local tests are the gate (+8 / −2)
- #107 feat(infra): duplication and layering checks, shared-code table, architecture reviewer agent (+1,772 / −131)
- #109 feat(backend): central logging with trace ids and a redaction guard (+1,283 / −118)
- #111 fix(backend): clean 4xx instead of 500 for huge ids, NUL bytes, null fields and bad tokens (+111 / −2)
- #112 fix(ml): place names match across accents, dots and apostrophes (+91 / −7)
- #113 fix(ai): redact names with de los/ibn-style particles and lettered street numbers (+45 / −2)
- #114 fix(evals): read label CSVs saved by Excel or Sheets (+27 / −3)
- #115 fix(frontend): expired suggestions, fact-date errors, focus ring and 7 review fixes (+311 / −43)
- #116 fix(evals): pasted (private) jobs never reach a tuning or evaluation run (+73 / −5)
- #117 feat(ai): PII bench (X23) and an opt-in tiny-LLM name pass after the rules (+1,487 / −0)
- #118 feat(frontend): Field notes theme and Today's 3 on the Radar (+315 / −126)
- #119 fix(frontend): answering "Needs your answer" updates the job and saves the right fact (+802 / −160)
- #120 fix(ml): context for ambiguous skills, licence/language/education matching, hybrid_rrf edge cases (+581 / −62)
- #121 fix(backend): public CV datasets: no 500 on odd PDF characters, better privacy recall, fewer job titles taken for names (+512 / −32)
- #122 fix(backend): sturdier Approve guard, atomic approve, fair login lockout, input bounds (+612 / −89)
- #123 fix(ai): rules for the X23 leaks: referees, sign-offs, ES/FR streets and birth dates, personal subdomains (+815 / −55)
- #125 fix(frontend): Radar filters in the URL, undo fact removal, collapsed application cards (+447 / −186)
- #126 docs(slides): outline and contributions for the 13-slide deck (+346 / −347)
- #132 docs(slides): outline and contributions data for the 12-slide deck (+93 / −69)
- #133 docs: recount contributions after #131/#132; Slack webhook is done (+11 / −10)
- #134 docs(report): final report mapped to the course learning outcomes (+528 / −0)
- #135 feat(evals): X24, smaller and faster PII second pass (keep the default) (+610 / −15)
- #136 docs: link the backup demo video from the README (+3 / −4)
- #137 docs: reconcile report, README and deck numbers; add tools-and-lessons table (+234 / −91)
- #138 fix(ai): demo answers that match the Radar and the posting text (+407 / −42)
- #139 fix(frontend): one request per double click; no Profile 422; shorter text (+130 / −12)
- #140 docs: final polish, Dec 8 recount, current README limits (+60 / −32)
- #141 fix(evals): db_table no longer changes DATABASE_URL for the whole process (+82 / −19)
- #142 test(applications): check event order against the write order (+9 / −1)
- #143 test(e2e): the journey test leaves the demo data as it found it (+56 / −11)
- #144 fix: match reasons name their real source; soft misses show as Ranked lower (+216 / −26)
- #146 Docs: make every number agree before submission (+113 / −83)
- #147 Refactor: one home for shared helpers, and the copy-paste guard in dev.py test (+428 / −209)
- #148 Docs: outline speakers after the rebalance (+8 / −6)
- #149 Real AI with one command, and the CV cleaning shown as it happens (+1,043 / −120)
- #151 Fix: human-label history rows, outputs and docs after #145 (+71 / −58)
- #152 Experiment X25: train the scorer on human labels plus rule-made examples (+721 / −6)
- #153 Docs: the team's human labels and X25 in every doc that said none exist (+80 / −33)
- #154 Docs: outline shows Lili's chosen What-broke card (+1 / −1)
- #155 Test: e2e suite passes in any order and twice in a row (+64 / −8)
- #156 Explain 'How it was scored' in one line (usability finding #2) (+26 / −7)

**Lili** (`liliperezc`), 4 PRs
- #5 feat(ml): synthetic profiles and blind human annotation dataset (+4,306 / −4)
- #13 feat(ml): expand skill taxonomy and improve eligibility gates (+2,327 / −109)
- #76 fix(ml): improve scorer correctness and ranking consistency (+1,111 / −35)
- #145 feat(ml): human-labelled matching evaluation and threshold calibration (+3,148 / −13)

**David** (`ddavidestebann`), 9 PRs
- #6 feat(frontend): toasts, retry states and mobile nav for login and shell (+118 / −31)
- #7  feat(frontend): richer radar cards, retry and empty states, drawer feedback (+189 / −56)
- #8 feat(frontend): private result card, character counter and retry on Check a job (+67 / −23)
- #9 Profile and Applications: CV upload, fact review, hard/nice toggles, skill gaps, deadlines (+453 / −108)
- #51 feat(frontend): assistant retry, feedback and approve flow; lab titles, metric help, retry and lazy charts (+263 / −42)
- #58 test(e2e): full user journey and 360 px smoke test; fix Profile layout on phones (+172 / −3)
- #60 docs: usability check guide and results template (PR 7) (+140 / −0)
- #131 docs: usability check results (5 sessions with people outside the team) (+34 / −7)
- #150 docs: note that Today's 3 was not re-tested (follow-up to #131) (+4 / −3)

**Carlos** (`ingepsicomaster`), 9 PRs
- #66 test(auth): cover auth failures and tenant isolation (PR 1) (+138 / −0)
- #72 fix(analyze): repeated pastes of the same job no longer return 500 (+25 / −1)
- #93 docs: add AI use entry for PR 2 (CV upload limits) (+1 / −0)
- #108 docs: add AI use entry for PR 3 (profile and preferences) (+1 / −0)
- #110 test(feed): check each feed filter, sort order and UNKNOWN jobs through real data (+95 / −0)
- #127 test(applications): check the event log, invalid moves and deadlines through the API (+48 / −0)
- #128 docs: add AI use entries for PR 4, PR 5 and PR 6 (+3 / −0)
- #129 docs(schema): draw the operational tables and fix the missed-fetch rule (+41 / −3)
- #130 docs: add AI use entry for PR 7 (schema diagram) (+1 / −0)

**Brayan** (`brayanroncancio12`), 3 PRs
- #81 feat(ai): agent_system v4 with a Citations section (+138 / −4)
- #89 feat(evals): X06 RAG floor sweep, keep 0.60 (+68 / −1)
- #92 docs(slides): slides 7 and 8 with v4, X06 and the re-run numbers; spe… (+62 / −44)

## Reviews and merges

Measured on Dec 8 with `gh pr list --state merged --limit 300 --json number,author,reviews,mergedBy`. The
planned review ring (`docs/PLAN.md` §3) did not happen:

| Measure | Count |
|---|---:|
| Merged PRs | 146 |
| PRs with any GitHub review | 21 |
| ... reviewed by Alejandro (all of them teammates' PRs) | 15 |
| ... with a GitHub Copilot review comment | 12 (6 also reviewed by Alejandro) |
| ... reviewed by any other teammate | 0 |
| Alejandro's 121 PRs with a human review | 0 |
| Merged by Alejandro | 145 (David merged his own #58) |

## Regenerate

Run from the repo root after `git fetch origin`. Use `--limit 300`: the repo has more than 100 merged PRs, so
the default limit silently drops the oldest ones.

```bash
# merged PRs per login: count and lines
gh pr list --state merged --limit 300 --json number,author,additions,deletions \
  -q 'group_by(.author.login)[] | "\(.[0].author.login) prs=\(length) +\([.[].additions]|add) -\([.[].deletions]|add)"'

# one person's PRs (the brief's command)
gh pr list --state merged --author <login> --limit 300 --json number,title,additions,deletions

# reviews and who merged (see "Reviews and merges")
gh pr list --state merged --limit 300 --json number,author,reviews,mergedBy

# commits that reached main without a PR
git log origin/main --first-parent --no-merges --format='%h %an %ad %s' --date=short

# areas a PR touched (top-level folders)
gh pr view <number> --json files -q '[.files[].path | split("/")[0]] | unique | join(",")'

# open PRs (to check who has work in flight)
gh pr list --state open --json number,title,author

# commits on main by author, without and with merge commits
git log origin/main --no-merges --format='%an' | sort | uniq -c
git log origin/main --merges --format='%an' | sort | uniq -c

# AI_USE.md rows per person (column 2 of the usage table)
awk -F'|' '/^\| 2026/{gsub(/ /,"",$3); print $3}' AI_USE.md | sort | uniq -c
```

When copying the output into the slide, use first names only (the mapping above); no emails and no other
personal details.
