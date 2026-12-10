# AI failure cases

Three lines: the AI's code and slides passed their own checks and still said something false. Each case below
was caught by something that looks at the result (a count over real data, a rendered page, a rehearsal), not by
rereading the code. Each ended with a test or a check that now stays.

Sources: the PR bodies and commits linked below. The full per-row record is in [AI_USE.md](../AI_USE.md).

## 1. A high fit score with nothing to check (#182)

**What the AI produced.** The scoring code computed a fit number from the must-have skills it found in a
posting. When it found none, the number was still high, so a posting with no skills extracted looked like a good match.

**Impact.** Running the checkers over 173 real postings showed how often it happens: the rule-based extractor
(the offline fake) found no must-haves in 64 of 173 postings (37%). Sonnet on the same postings found none in
5 of 173 (3%), so 59 of the 64 were extraction misses, not postings without requirements. Before the fix those
64 averaged 0.73 fit. The README's own limits table records the same symptom: 4 of 8 "strong" labels on that run
were jobs that listed no hard skills.

**How it was caught.** Not by a unit test. It showed up when about 230
real postings went through the checkers and the results were counted.

**Fix.** When a posting lists no skills, fit is capped at 0.60 (below "strong") and the first open reason says
"No required skills were found in this posting; read it to check the fit." The same PR fixed rule bugs found in
that run: a deadline dated today counted as closed (now compared by calendar day), "150 years ago" read as years
of experience (a new `years_required()` skips company and legal age), "MSc or PhD" read as PhD required, and an
optional co-op term gate. The PR records a failing test written first for each bug (7 commits, each with its test).

**Lesson and guard.** A score needs a visible state for "I had nothing to check". The cap and its message are
tested, and the real-posting count is now how we judge a scoring change, not only the unit tests.

## 2. A deck PDF that contradicted its own first slide (#185)

**What the AI produced.** The deck exporter that builds the PDF and PowerPoint stills captured slide 2 at its
last animation beat: the empty-feed aside, "No strong matches today". Slide 1 says AutoCV found "2 worth a look".

**Impact.** The file uploaded to D2L would have contradicted itself.

**How it was caught.** Viewing every page of the exported PDF, not the live deck (the live animation was fine).

**Fix.** The exporter reads a per-slide `data-pdf-beat`, so slide 2's still ends on "2 worth a look". The same
pass shortened slide 7's takeaway so it fits on one line (commit message: "so it fits on one line").

**Lesson and guard.** Check the artifact that is submitted, not the source it came from. The PR's check table
now includes "every PDF page viewed".

## 3. Slides that described a plan we had dropped (#185)

The slides said "Demo day runs locally" and "the free host sleeps, so the demo runs locally" after the plan
became a live EC2 run with Bedrock models. The slide 9 text, the cost card, CI wording and the Q&A notes were
rewritten in #185, and `NUMBERS.md` gained a sourced demo-day cost table. Caught in the final deck pass before it was frozen (`docs/DEMO.md` records the freeze). Guard: the deck's numbers are sourced in `NUMBERS.md`.

## 4. A guardrails template that broke the scripted demo (#184)

The AI's first `infra/deploy/demo.env.example` set `DEMO_PERSONA_READONLY=true`. With that, the scripted demo's
write steps as Ana (answer a fact, Approve, Check a job) return 403; the PR's own risk note says so. Fixed in
`4a64dc4` and `2d71e60` (the key is `false`, and its comment now says why). Guard: the PR ran the demo smoke
with the demo values as well as with the defaults, which is how the 403s were seen.

## 5. A deploy step that reported success and did nothing (#179)

`ship-db` printed success but restored nothing: the restore script reaches the server on stdin and the first
`docker compose exec` swallowed the rest of it, so `pg_restore` never ran and the server kept only its 33 seed
postings. Caught in a rehearsal run. Fix: `</dev/null` on every docker command in the remote script, and the
step now fails unless the script prints its `restore-finished` marker. A test cycle then restored 230 active
postings and 4,001 Titan vectors, and destroyed the stack. Guard: a step must prove it finished, not just exit 0.

## Cases still open

The Profile page text says "up to 20 MB" while the demo cap is 5 MiB (`MAX_CV_UPLOAD_BYTES` is 20 MiB by
default and 5 MiB in `demo.env.example`). The fix (`ec35028`, "CV upload copy and check say 5 MB") is on
`feat/demo-day-ec2-deck`, not yet merged: fix in progress.

## Other cases (already in AI_USE.md)

| Case | Who | What went wrong | How it was caught |
|---|---|---|---|
| Playwright test picked a row by job title | David | several demo jobs share a title, so it changed the wrong row | the failing Playwright run; now tracks the row by id |
| Three wrong auth tests | Carlos | two tokens under the 10-character minimum, one test patched the function it checked, one compared values instead of ids | the failing tests (no production code changed) |
| Tests that passed with no data | Carlos | the UNKNOWN test had no UNKNOWN job; the education test checked an empty list | each test now checks its data first, then a mutation check |
| Test that passed before the fix | Carlos | stale database path read after `db_table` changed `DATABASE_URL` | the test passed before the fix; path read moved |
| Wrong rule in the docs | Carlos | text said "gone after two misses in a row"; code counts misses on different days | Carlos checked the code (#131) |

## What we changed in how we work

- View every rendered page of what we submit (PDF, PPTX) before freezing it; `every PDF page viewed` is a row in the PR check table.
- Count a scoring change over the real postings, not only over fixtures.
- Write the failing test first for each scoring rule bug (#182: 7 commits, each with its test).
- Rehearse the deploy end to end before demo day; deploy steps must print a marker that proves they finished (#179).
- Run the demo smoke with the demo values, not only the defaults (#184).
- Tests must check their own data first, then be run against the broken code (mutation check), as in the rows above.
