# David — frontend and UX

> **Start with `docs/briefs/david-pending.md`.** It is the short, current to-do list (as of Dec 7): what is due
> on Tue Dec 8, what is already built and by whom, and how to prove each item. This page is the original Phase 1
> brief, written before most of the frontend was built; keep it for the design rules and your area.

Read `docs/briefs/00-everyone.md` first.

**You own:** `frontend/` (pages, components, design tokens in `src/design/tokens.ts`, API client) and
`tests/e2e/`. You also drive the live demo.

**Why it matters:** the professor's main UX feedback was that it must be simple to navigate and the
user's journey must actually complete. The demo is 6 of the 12 minutes and it all happens in your UI.

## Design rules (keep them in every PR)
- Four main screens (Radar, Check a job, Applications, Profile) plus the Ask side sheet and the internal Lab.
- **One primary (marigold) button per screen.** Short labels in plain words: "Needs your answer",
  "Checking jobs", "Blocked: requires P.Eng.". Never "cosine", "embedding", "queue" in default views;
  details go behind "Why?".
- Status is never shown by color alone: icon + word (✓ Strong, ◐ Possible, ⛔ Blocked).
- Every async view has loading, empty and error-with-retry. No fake progress percentages; show the
  step and the time ("Last checked 08:00").
- 360 px mobile without clipped content; keyboard-only works; visible focus; labelled icons.
- Theme: background #FAF7F2, ink #1B2A41, marigold #E8A33D (dark text on it), Inter, 16 px, 8-px grid.

## Phase 1 work, in order
1. **Login + shell polish** (PR 1): Google button when configured, demo buttons, nav with the active
   state, the Ask sheet trigger, toasts.
2. **Radar** (PR 2): cards (title, company, city + mode, pay, deadline, fit badge, 3 reasons, unknown chips),
   filters, sort, empty state "No strong matches today. We checked N jobs.", the detail drawer (gates with
   posting quotes, top-3 explanations in plain words, missing skills, "This is fit, not a hiring
   probability", Save / Mark applied, 👍/👎).
3. **Check a job** (PR 3): paste box with a character counter, the same result card, labelled "Private, source
   not verified".
4. **Profile + Applications** (PR 4): CV upload with progress and errors, facts list with evidence quotes
   and confirm/edit/remove, a preferences form with hard/nice toggles, skill gaps with checkboxes;
   applications list, status change, deadlines.
5. **Assistant + Lab** (PR 5): tool chips showing "why", clickable sources that open the job drawer, no-match styling,
   Approve/Cancel cards. Lab: metric-over-time charts per suite, a latest-by-variant table, LLM stats, ingest runs.
6. **E2E journey + screenshots** (PR 6): Playwright covering sign in → upload CV → confirm facts → strong match →
   Why → Mark applied → appears in Applications, plus a 360 px smoke test. Put screenshots in `docs/screenshots/`
   for the README.
7. **A 5-minute usability check** with 2–3 classmates or friends (tasks: find a good job, check a pasted job,
   mark applied). Note completion, time and confusion in the README. Report what you actually saw, not what you hoped.

Regenerate API types whenever the backend changes: `npm run gen:api` (API running).


## Due Tue Dec 8: your part of the final presentation

Moved to `docs/briefs/david-pending.md` (section 1). Issue: **#46**.

## Lab additions
Show the new `rag_quality` metrics (groundedness, faithfulness, unsupported claim rate) and the retrieval
precision/recall in the Lab charts. Stretch: a per-answer trace timeline (tool calls, latency) from `llm_calls`.

## Phase 2+ (after Dec 10)
A tailored CV preview and approval screen, an application prep view, an action inbox for "needs your answer"
questions from auto-apply, and a calendar view of deadlines.

## You present
You drive the demo (minutes 2–8) and record the 3-minute backup video on **Tue Dec 8**; its link goes in the
README's "Demo video" line, which the course requires. In Q&A, be ready for: "how does
the UI show where an AI answer came from?", "what happens when the API fails?", "why these screens?".
