# Usability check (5 minutes per person)

A small, honest test of the four main screens with 2–3 people who did not build the app. It is not a study. It tells us where a first-time user gets stuck, so we can fix the worst thing before the demo.

**Rule: report what you actually saw, not what you hoped.** If someone failed a task, write "No". If you gave a hint, write "With help". Never fill in a number you did not measure. A table with two "No" answers and the fixes we made is worth more than a perfect one.

## Before you start

- App running (`python scripts/dev.py` or the deployed URL), signed in with the **Ana (demo)** button. No real CV, no real names, no real company data on screen.
- Use a desktop browser for most people. Ask **one** person to do it on a phone, or in a browser window narrowed to 360 px wide.
- Use a phone or a stopwatch for time. Start when you finish reading the task, stop when they say "done" or you reach the 2-minute cap.
- Ask the participant's permission to write down what they say. Do not write their name in the repo: use P1, P2, P3.
- If you change the app after a session (a fix), say so in the log below, so the next person does not test a different app without it being recorded.

## Say this at the start (about 30 seconds)

> "We are testing the app, not you. You cannot do anything wrong. Please think out loud: say what you are looking at and what you expect to happen. I will not help, because I want to see what is unclear. If you get stuck for a long time I will tell you, and we move on."

## Facilitator rules

- Read each task aloud once. Do not explain the screen names or point at anything.
- Do not answer "what does this mean?". Say: "What do you think it means?"
- After **2 minutes** on a task, stop it and mark **No**. After a hint, mark **With help**.
- Write down exact words when someone is confused or surprised. Quotes are the most useful part.
- Total time: about 5 minutes for the three tasks, plus 1 minute for the two closing questions.

## The three tasks

Read them as written. Do not add words.

### Task 1: Find a good job

> "You are looking for a data analyst job in Toronto. Find one job you would think about applying to, and tell me why the app says it fits you."

Done when the participant opens a job and reads, in their own words, at least one reason from "Why it fits" (a matched skill, a location, or a gap). Fit labels alone ("Strong") do not count: they must say why.
Watch for: do they find the Radar? Do they open a card? Do they notice "This is fit, not a hiring probability."?

### Task 2: Check a pasted job

> "A friend sent you this job text. Find out how well it fits you."

Give them this text on paper or in a message (it is synthetic):

```
Junior Data Analyst in Toronto, hybrid. Requirements: Python, SQL and a bachelor degree. Pay 60,000 CAD per year.
```

Done when the participant opens **Check a job**, pastes the text, presses **Score this job**, and reads the result (they can say how well it fits, or mention that it is private / not verified).
Watch for: do they find the screen from the menu? Do they know the title and company are optional? Do they understand "Private, source not verified."?

### Task 3: Mark it applied

> "You decided to apply to a job. Mark it as applied, then show me where you would look to see it later."

Done when the participant marks a job as applied from the job panel and then opens **Applications** and points at it under **Applied**.
Watch for: do they find the button? Do they know what happened (toast, status)? Do they find Applications on their own?

### Bonus (only if there is time left, do not time it)

> "Ask the app a question about your jobs, for example which jobs are in Ottawa."

Done when they open **Ask**, send a question, and say where one of the sources came from.

### Closing questions (ask both, write the answer)

1. "What was the most confusing moment?"
2. "How easy was it overall, from 1 (hard) to 5 (easy)?"

## Results sheet

Make one copy of this block per person. Leave a field empty if you did not see it.

```
Participant: P_    Date: ____    Device: desktop / phone / 360 px window
Familiar with job apps? yes / no     Used the app before? yes / no

Task 1  Find a good job        Done: Yes / With help / No    Time: ___ s
  Confusion / quotes:
Task 2  Check a pasted job     Done: Yes / With help / No    Time: ___ s
  Confusion / quotes:
Task 3  Mark it applied        Done: Yes / With help / No    Time: ___ s
  Confusion / quotes:
Bonus   Ask a question         Done: Yes / With help / No / Skipped

Most confusing moment (their words):
Ease rating (1–5):
Anything that looked broken (clipped text, side scroll, nothing happened):
```

## Summary table

Fill this in from the sheets after the last session. Count only what you saw.

All five sessions were with a person from outside the team, brought in by a teammate: P1 Carlos, P2 Alejandro, P3 Lili, P4 Brayan, P5 David's roommate. P1 and P5 were on a phone (360 × 800 and 365 × 667); P2–P4 were on a desktop.

| Participant | Device | Task 1 | Task 2 | Task 3 | Ease (1–5) | Main confusion |
|---|---|---|---|---|---|---|
| P1 | phone 360 × 800 | Yes, 15 s | Yes, 6 s | Yes, 5 s | 4 | Did not know where to start |
| P2 | desktop | With help, 20 s | Yes, 12 s | Yes, 8 s | 3 | Search icon or Radar? Had to explore the options first |
| P3 | desktop | Yes, 7 s | Yes, 5 s | Yes, 5 s | 5 | None reported |
| P4 | desktop | Yes, 30 s | Yes, 10 s | Yes, 4 s | 4 | None reported (praised the layout) |
| P5 | phone 365 × 667 | Yes, 6 s | Yes, 8 s | Yes, 5 s | 5 | Unclear what "How It Was Scored" is for |

Totals: Task 1: 4 / 5 without help (P2 with help). Task 2: 5 / 5. Task 3: 5 / 5. Bonus (Ask a question): 5 / 5, not timed.
Median time: 15 s (Task 1), 8 s (Task 2), 5 s (Task 3). Ease: mean 4.2, median 4 (n = 5; a hint, not a statistic).

**Correction to P5's sheet.** The sheet first recorded Task 1 at 120 s and Task 2 at 180 s. The facilitator reported that the real times were 6 s and 8 s: the participant kept going after finishing, to explore the app. The table uses the corrected times. Under the 2-minute rule the original values would have counted as "No", so this correction is what the facilitator observed, not what the sheet said at the time.

## Issues and fixes

Rank by how many people hit it and how badly it blocked them. Fix at most the top 1–2 before the demo; list the rest as known limits.

| # | What happened (who, which task) | Severity (blocker / slows them / minor) | Fix made (PR or commit) or "not fixed, because…" |
|---|---|---|---|
| 1 | Two people did not know where to start or whether to use the search icon or Radar (P1, P2; P2 needed a hint on Task 1) | slows them | Not re-tested. "Today's 3" (#118, merged the same day as the sessions) targets this; we do not know yet whether it solves it |
| 2 | "How It Was Scored" purpose was unclear (P5) | minor | Not fixed. Candidate for a one-line explanation in the drawer |
| 1 | Two people did not know where to start or whether to use the search icon or Radar (P1, P2; P2 needed a hint on Task 1) | slows them | Not fixed yet. Check whether the first-run tour already covers this before adding anything |
| 2 | "How It Was Scored" purpose was unclear (P5) | minor | Fixed in feat/frontend-scored-explainer: one plain line under the heading, visible before the panel is opened ("The fit number behind the label, what moved it most, and other scorers for comparison."). Not re-tested with users |
| 3 | No broken layout, clipped text or side scroll reported on phone or desktop (P1, P5) | — | Nothing to fix. This is what the phone check was for |

Severity guide: **blocker** = they could not finish; **slows them** = finished but hesitated or needed a hint; **minor** = noticed it, kept going.

## README section (paste after the sessions, fill every blank from real data)

Copy this under the frontend/UX part of `README.md`. Delete any sentence you cannot back with your sheets.

```markdown
### Usability check

We watched N people (P1–PN; N on a phone-sized window) do three tasks in about 5 minutes each: find a good job, check a pasted job, and mark a job applied. They used the demo account and a synthetic job text. No one was told where to click.

| Task | Done without help | Done with help | Not done | Median time |
|---|---|---|---|---|
| Find a job and say why it fits | _ / N | _ / N | _ / N | _ s |
| Check a pasted job | _ / N | _ / N | _ / N | _ s |
| Mark applied and find it in Applications | _ / N | _ / N | _ / N | _ s |

Average ease rating: _ / 5 (N people, so this is a hint, not a statistic).

**What confused people:** <one or two sentences, with a short quote if we have one>.

**What we changed because of it:** <the fix and where it is, for example "PR #__: …">, or "Nothing yet. We did not have time to fix <issue>".

**What we did not test:** <for example: screen readers, more than N people, people who are not students>.
```

## For the slide and Q&A

One sentence for the Q&A of the live demo (slide 4; the old "UX choices" slide was folded into it), only after the sessions: "N of M people finished <task> without help; the biggest stumble was <what>, and we <fixed it / listed it in Known limits>." If someone asks "how do you know the design works?", answer with the table and say plainly that N is small.
