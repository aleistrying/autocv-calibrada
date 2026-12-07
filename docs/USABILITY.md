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

| Participant | Device | Task 1 | Task 2 | Task 3 | Ease (1–5) | Main confusion |
|---|---|---|---|---|---|---|
| P1 | | | | | | |
| P2 | | | | | | |
| P3 | | | | | | |

Totals: Task 1 ___ / ___ without help. Task 2 ___ / ___. Task 3 ___ / ___. Median time: ___ s / ___ s / ___ s.

## Issues and fixes

Rank by how many people hit it and how badly it blocked them. Fix at most the top 1–2 before the demo; list the rest as known limits.

| # | What happened (who, which task) | Severity (blocker / slows them / minor) | Fix made (PR or commit) or "not fixed, because…" |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |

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

One sentence for slide 11 ("UX choices"), only after the sessions: "N of M people finished <task> without help; the biggest stumble was <what>, and we <fixed it / listed it in Known limits>." If someone asks "how do you know the design works?", answer with the table and say plainly that N is small.
