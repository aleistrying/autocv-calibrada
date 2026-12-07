# David: what is still pending (as of Mon Dec 7)

`docs/briefs/david.md` is your original Phase 1 brief (your area, the design rules, the 7 build items). Most of
those items are built and merged, so this page is the short list of what is left, how to prove each item, and how
your coding agents should work on it.

**In one line:** the app is built. What is left is mostly yours to *do*, not to code: post on #46 and #62, run the
usability check, record the backup video, and drive the demo on Thursday.

## 1. Deadlines

| When | What | Where |
|---|---|---|
| **Tue Dec 8** | Write-up + the 5 hardest-problem answers; tick the boxes (your 2 merged PRs are already done, see section 2) | issue #46 |
| **Tue Dec 8** | Your "What broke" card and context dump (paste the prompt from the issue into your own session) | issue #62 |
| **Tue Dec 8** | Record the 3-minute backup video; its link goes on the README's "Demo video" line (the course requires it) | `README.md` line 12 |
| Tue Dec 8 | Usability check with 2-3 people, results in the README (slide 11 needs one sentence from it) | `docs/USABILITY.md` |
| Tue Dec 8 | Rehearsal #1: drive the demo end to end once, with Brayan on the assistant part | group chat |
| Wed Dec 9 | Fixes only. Rehearsal #2. D2L submission at 11:59 pm (team target 18:00) | `docs/PLAN.md` |
| **Thu Dec 10** | You drive the live demo (minutes 2-8) and present slide 11 "UX choices" | `docs/slides/OUTLINE.md` slides 3 and 11 |

## 2. Done so far

You have **7 merged PRs**, so the "at least 2 merged PRs" rule on #46 is already met. Put these links in the
boxes on #46: #6, #7, #8, #9, #51, #58, #60.

Your brief's 7 Phase 1 items, checked against `git log -- frontend/ tests/e2e/` and the merged PRs:

| # | Item in `david.md` | Status | Who did it |
|---|---|---|---|
| 1 | Login + shell (Google button when configured, demo buttons, nav active state, Ask trigger, toasts) | Done | **David #6**. Later redesign by Alejandro: #50 (theme, icon nav, phone tab bar), #82 (two-column login, email sign-in, About page) |
| 2 | Radar (cards, filters, sort, empty state, drawer with quotes, Save / Mark applied, thumbs) | Done | **David #7** (cards, retry and empty states, drawer feedback). Later by Alejandro: #50, #61, #63 (filter chips, sort control, drawer), #78 (empty state says why), #84 (coloured fit edge) |
| 3 | Check a job (paste box, counter, "Private, source not verified") | Done | **David #8**. Later by Alejandro: #65 (one input for a link, a file or text) |
| 4 | Profile + Applications (CV upload, facts with quotes, hard/nice toggles, skill gaps, statuses, deadlines) | Done | **David #9**. Later by Alejandro: #67 (sorted facts, onboarding wizard), #84 (CV picker, "See what the AI sees") |
| 5 | Assistant + Lab (tool chips with why, sources, no-match, Approve/Cancel; Lab charts, LLM stats, ingest runs) | Done | **David #51** (retry, feedback, approve flow, Lab titles and metric help). Alejandro #56 put #51's details back on the redesign |
| 5b | "Lab additions": rag_quality and retrieval metrics in the Lab | Done | The Lab draws every suite's metrics (Day-0 skeleton); **David #51** added the plain titles and help lines (groundedness, faithfulness, unsupported claims, context precision/recall). The stretch "per-answer trace timeline" is **not built** |
| 6 | E2E journey + 360 px smoke test + screenshots | Done | **David #58** (`tests/e2e/full-journey.spec.ts`, both tests, desktop and 360 px). The README did not show the screenshots, most were from before the redesign, and nothing could regenerate them: **closed by Alejandro** on `feat/frontend-readme-screens` (pushed, not merged yet): `tests/e2e/screens.spec.ts`, every picture refreshed, a "Screens" README section, and the tour spec that failed on main fixed |
| 7 | 5-minute usability check with 2-3 people | **Half done** | **David #60** wrote the guide and the results sheet (`docs/USABILITY.md`). The sessions have **not** been run and the README has no results yet |

Not done from `david.md` and not expected before Dec 10: the Lab trace timeline (stretch) and Phase 2+ screens.

## 3. Pending list (in priority order)

Setup for every local check (from `docs/briefs/00-everyone.md`): `python scripts/dev.py db` once, then
`python scripts/dev.py dev` and open http://localhost:5173. For Playwright: also run
`python scripts/dev.py eval` once (the Lab specs need eval runs; `db` does not add them), then the API alone
(`python scripts/dev.py api`) and the tests from `frontend/` (they start Vite themselves).
`full-journey.spec.ts` needs a fresh database: if it says no facts to review, delete `var/calibrada.db` and
run `db` and `eval` again.

**P1. Issue #46: write-up and hardest-problem answers** (due Tue Dec 8).
- What: one comment with (a) 2-3 things you built, with PR links from section 2, written the way you would say
  them on the slide; (b) the 5 answers (1-3 lines each). Tick the 4 boxes.
- Be accurate: say what *you* built (section 2, bold names). The redesign is Alejandro's; the slide is checked
  against Git.
- Done when: the comment is posted and the boxes are ticked.
- Prove: `gh issue view 46 --comments`

**P2. Issue #62: "What broke" card.**
- What: paste the prompt from #62 into the Claude session you used for the frontend; post its output as a
  comment. Check it has no keys, emails or real CV text before posting.
- Done when: your comment is on #62 and your box is ticked.
- Prove: `gh issue view 62 --comments`

**P3. Usability check with 2-3 people** (brief item 7; slide 11 quotes it).
- What: follow `docs/USABILITY.md` exactly: 3 tasks, 2-minute cap each, P1-P3 (no names), one person on a phone
  or a 360 px window. Paste the "README section" template from that file into `README.md` with your real
  numbers. Fix the top issue only if it is small; otherwise list it as a known limit.
- Files: `README.md` (new "### Usability check" section), `docs/USABILITY.md` (summary table and issues log).
- Done when: the README section has real counts and times, merged through your own PR from
  `docs/frontend-usability-results`.
- Prove: `grep -n "### Usability check" README.md`

**P4. Backup demo video (3 minutes)** (due Tue Dec 8; the course requires the link).
- What: screen-record the demo flow below, at most 3 minutes, no real CV or personal data on screen (use Ana or
  Ben). Upload it where the team can open it (unlisted YouTube or a shared Drive link) and put the link on the
  README's "Demo video" line in a small PR.
- Done when: `README.md` line 12 has a working link instead of "link added here once recorded".
- Prove: `grep -n "Demo video" README.md`

**P5. Drive the live demo (minutes 2-8 on Thu Dec 10).**
- Flow (from `docs/slides/OUTLINE.md` slide 3, same as the e2e journey): sign in as Ana → Profile: upload a CV,
  confirm facts → Radar: open a Strong card, read "Why it fits" → Check a job: paste the synthetic posting from
  `docs/USABILITY.md` → Ask (Brayan narrates): a question with sources, a no-match, a change that waits for
  Approve → Applications.
- Write the slide 3 speaker notes with Brayan after rehearsal #1, and the slide 11 notes plus your 3 Q&A answers
  ("how does the UI show where an AI answer came from?", "what happens when the API fails?", "why these
  screens?"). Post them on #46; Alejandro puts them in the deck.
- Done when: you have driven the whole flow in under 6 minutes at both rehearsals.
- Pre-flight check the morning of the demo (all must pass):
  `cd frontend && npx playwright test journey.spec screens.spec` (once `feat/frontend-readme-screens` is
  merged; before that, `npx playwright test journey.spec`)

**P6. Optional frontend gaps** (only after P1-P5, one small PR each from `feat/frontend-<thing>`; from
`docs/KNOWN_ISSUES.md`, "UI/UX loop").
- Applications uses a native `<select>` for the status and a native date input for "Your deadline". Fix: a
  custom picker like `frontend/src/pages/profile/KindPicker.tsx`. Done when `profile-applications.spec.ts`
  passes with the new picker on desktop and 360 px.
- Check a job keeps its explanatory subtitle (the one-title-per-level pass skipped it). Done when the page has
  one title and `check-job.spec.ts` passes.
- The Lab's "Latest run per variant" table is very wide and mostly dashes (one column per metric of every
  variant; see `docs/screenshots/lab-desktop.png`). Fix: transpose it (one row per metric) or show only the
  metrics each variant has. Done when `assistant-lab.spec.ts` passes and the table fits 1366 px with no inner
  scroll.
- The Lab's per-answer trace timeline (stretch in `david.md`) is Phase 2 unless everything above is done.
- Prove for each: `cd frontend && npm run lint && npm run build && npx playwright test`

## 4. Instructions for David's coding agents

**Do the human tasks first.** P1-P5 are things David does himself (posting, testing with people, recording,
presenting). An agent may help him draft the #46 write-up or fill the README template from his own notes, but it
must never invent usability numbers, quotes or results.

**For a code change (P3's fix or P6), loop until it is clean:**
1. Read `AGENTS.md`, `docs/UI_PRINCIPLES.md` and the design rules in `docs/briefs/david.md`.
2. Write or extend the Playwright test first (`tests/e2e/`), so it fails on the old screen.
3. Make one change in `frontend/src/`.
4. Run, from `frontend/`: `npm run lint && npm run build && npx playwright test` (the API must be running:
   `python scripts/dev.py api`). Then from the repo root: `python scripts/dev.py test`.
5. Look at the screen at 1366 px and at 360 px, light and dark, and fix what you see (clipped text, side scroll,
   two primary buttons, colour as the only cue).
6. Refresh the pictures if the screen changed: `cd frontend && SHOTS=1 npx playwright test screens.spec full-journey.spec`.

Then open **one small PR per change** with a before/after screenshot and the pasted test output.

**Rules from `AGENTS.md` that apply here:** synthetic data only (Ana, Ben, the fixtures), no real CVs or names on
screen or in Git; no keys in Git; commits authored by David with his own git identity, no AI co-author trailers;
one line in `AI_USE.md` per AI-assisted change; never push to `main`; shared contracts
(`backend/app/schemas.py`, `frontend/src/api/types.ts` mirrors it) only in small additive PRs reviewed by their
owner.
