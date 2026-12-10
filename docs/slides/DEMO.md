Deck frozen 2026-12-09 for the D2L submission: changes after this go in a new file, not the submitted PPTX/PDF.

# Presentation day: deck + live demo

## The plan for Dec 10: present from EC2, Local as the fallback

Open **https://16-54-36-177.sslip.io/slides/deck.html** (full screen, F11). The deck and the app come from the
EC2 server (Caddy serves `docs/slides` next to the app), so slide 4 embeds the live app on Bedrock. The **Local / EC2**
switch above the app on slide 4 shows which one you are on; **Local** opens the same slide on
`http://localhost:8765/slides/deck.html`, so keep `python3 docs/slides/demo/serve.py` running on the laptop as the
fallback. `?ec2=<url>` points the switch at another server (remembered in the browser).

```bash
AWS_PROFILE=factu-test infra/deploy/demo_day.sh reserve-ip   # prints the URL; already reserved: 16.54.36.177
AWS_PROFILE=factu-test DB_SNAPSHOT=~/autocv-local/demo_snapshot.dump infra/deploy/demo_day.sh up   # https://16-54-36-177.sslip.io
AWS_PROFILE=factu-test infra/deploy/demo_day.sh smoke        # /health, frontend, /slides/deck.html, Bedrock: "smoke: PASS"
python3 docs/slides/demo/serve.py                            # the Local fallback, in another terminal
```

What is different on EC2:

- **No data reset.** The server has no `/demo/reset` (it answers 404), so Ana's data stays as the last run left it.
  The auto demo still signs in as Ana and runs step by step, but run it (or answer PMP and Approve by hand) **once**;
  a second run, Restart or a step back (←) may stop with a message pointing to Local. Rehearse on Local. To put
  Ana back as the snapshot has her (PMP unanswered, nothing saved), run the same `up` with `DB_SNAPSHOT` again.
- **Ana's feed** reads "10 matches · 230 jobs checked" (measured 2026-12-10 on the snapshot): **"Today's 3"** is Data
  Analyst (Rideau Health Analytics), Data Analyst, Public Health (Capital Region Health Unit) and Data Analyst, Project
  Delivery (the PMP "Needs your answer" card), then **"Also worth a look"**: 7 rows. Local (serve.py, fixtures only)
  shows 6 jobs in all.
- **Skill gaps:** show them **before** the Approve step: ask the assistant "What should I learn to be ready for a data
  analyst job?" (tool: skill_gaps; offline it names R for Data Analyst, Public Health). The Profile's Skill gaps card
  only counts saved jobs, so before a save it asks you to save one, and once the Insurance Data Analyst job is saved
  it reads "No gaps".
- After the talk: `demo_day.sh down` stops the instance and keeps the IP (about USD 0.12/day);
  `demo_day.sh destroy` removes everything, the IP included.

## Local (the fallback, and how rehearsals run)


One command starts everything the deck needs. Nothing goes to the network: fake AI, no keys, no Slack,
no Google login.

## Before the class (5 minutes)

```bash
cd autocv-calibrada
git pull                              # main, with the latest UI
python3 docs/slides/demo/serve.py     # builds the app, seeds the demo data, starts it
```

Then open **http://localhost:8765/slides/deck.html** in the browser, full screen (F11).

Right before presenting (after any rehearsal or test run):

- [ ] Reset the demo data: `curl -X POST http://localhost:8765/demo/reset` (answers `{"ok": true, ...}` in about
      1.5 s), or press **0** on the Live demo slide. Ana and Ben go back to the seeded state: no PMP answer, no
      jobs saved during a rehearsal.
- [ ] Never run `tests/e2e/full-journey.spec.ts` (or another spec in `tests/e2e/`) against the demo server or its
      database (`var/deck-demo.db`): it signs in as Ben and leaves him extra saved jobs. If it happened, reset as
      above. (`record.py` is fine: it resets first.)

## Four ways to run the demo (pick one the day before)

(a) **AWS + Bedrock** (public URL, real model, no keys on the server). `infra/deploy/demo.env` as in
`infra/deploy/README.md`, "Amazon Bedrock on the server", then:

```bash
aws sso login --sso-session source-sso
AWS_PROFILE=factu-test infra/deploy/demo_day.sh plan
AWS_PROFILE=factu-test infra/deploy/demo_day.sh up       # prints the URL; the Bedrock role is created and attached
AWS_PROFILE=factu-test infra/deploy/demo_day.sh ship-db ~/autocv-local/demo_snapshot.dump   # pre-built catalog + vectors
AWS_PROFILE=factu-test infra/deploy/demo_day.sh smoke    # must end "ai OK" and "smoke: PASS"
AWS_PROFILE=factu-test infra/deploy/demo_day.sh destroy  # after the talk: type the name; verifies nothing is left
```

The dump comes from `AWS_PROFILE=factu-test python scripts/db_snapshot.py build --out
~/autocv-local/demo_snapshot.dump --local-postings ~/autocv-local/my_postings.jsonl`, run on the laptop the day before:
every posting and fact is embedded with Titan once there, so the server only embeds the assistant's questions
(`infra/deploy/README.md`, "A pre-built database"). `smoke` then also prints the posting and cached-embedding counts.

(b) **Local + Bedrock** (this laptop, real model; needs the network):

```bash
aws sso login --sso-session source-sso
AWS_PROFILE=factu-test LLM_PROVIDER=bedrock LLM_MODEL=amazon.nova-micro-v1:0 BEDROCK_REGION=us-east-1 \
  python3 docs/slides/demo/serve.py --real-ai
```

It prints `real AI: amazon.nova-micro-v1:0 (bedrock, us-east-1, ...)`. Embeddings are fastembed unless
`EMBED_PROVIDER=bedrock_titan` is set (the seeded database follows it).

(c) **Local offline fake** (no network, no keys; the safe default): `python3 docs/slides/demo/serve.py`

(d) **Backup video**, if everything else fails: open `docs/slides/media/demo-ana.mp4` in any player (or press **V** in
the deck).

## Two screens: presenter view on the laptop, deck on the projector

1. Plug in the projector and set the displays to **extend**, not mirror.
2. Open the deck (above) and drag its window to the projector, then press **F11** there.
3. Press **S** in the deck (or press **N** and click **Presenter view**). A second window opens: keep it on
   the laptop screen. Both windows must be in the same browser, from the same address.
4. Drive the talk from either window: →/← and the big Next/Back buttons in the presenter view move the deck,
   and the slide list on the right jumps to any slide.

The presenter view shows the slide and the step you are on ("step 3 of 8"), the cue for that step
highlighted (done steps muted, later ones dimmed), the "Say" opening line, the "If asked" Q&A facts, what
comes next, the total timer against the 11:03 plan (the limit is 12:00), and this slide's time against its budget. The timer
starts on the first slide change; **T** pauses it. The projector never shows notes unless **N** is pressed.

One screen only: press **N** for the same cues in a panel under the slide.

Notes live in each slide's `<aside class="n">`: `p.say`, `ol > li[data-beat=k]` (one short cue per step:
the scene's beat, a plain slide's build step, or the demo's stop) and `p.ask`. Budgets are each section's
`data-time` in seconds.

`serve.py` is the normal app (the same FastAPI backend and the same built React frontend) started in
demo mode:

| What it does | Why the deck needs it |
|---|---|
| Builds `frontend/dist` and serves the app and the deck from one address | the auto-demo moves a cursor inside the app; a browser only allows that when the deck and the app come from the same address |
| Starts the API on its own demo database (`var/deck-demo.db`), seeded with Ana, Ben and one synthetic PMP posting | the "Unknown asks you" step needs a posting with an unknown requirement; your real data is never touched |
| Fake LLM, judge and embeddings; scheduler, live ingest, Slack and Google login off | works offline, gives the same result every time |
| `POST /demo/reset` restores the demo database in about 1.5 s | Restart really starts over |
| Serves videos with byte ranges | the backup video can be scrubbed |

Options: `--port 8765`, `--api-port 8010`, `--no-build` (skip the frontend build if nothing changed).

## During the talk

The arrow keys move through the slides and each animation's steps. Every slide arrives showing only its
title (step 0); the first → starts its animation, and ← at step 0 goes to the previous slide. On slide 4 (Live demo):

| Key | Action |
|---|---|
| A | start the auto-demo (stops after each step) |
| → / ← | next step / back one step |
| P | pause or resume (demo or video) |
| 0 | restart from zero (resets Ana's data, about 3 s) |
| M | switch between step mode and play-through (4.5 s per stop) |
| V | backup video (drag the timeline; ←/→ jump 5 s when the video has focus) |
| Esc | give focus back to the deck |
| S (any slide) | open the presenter view |
| N (any slide) | speaker notes under the slide |
| M (on the "Under the hood" slide) | the Slack chime on or off |

Buttons on the slide do the same: Live, Auto demo, Backup video, Back, Restart, Mode, Next.

What the auto-demo shows, as Ana:
1. A short feed: cards with three checkmark reasons.
2. "Needs your answer: do you hold PMP?" quotes the posting; "Yes, I hold it" makes the job Eligible.
3. The assistant answers "Which jobs match me in Ottawa?" with its sources.
4. "Save the Insurance Data Analyst job" becomes a proposal; nothing changes until Approve.

Slack digest, live (needs a real Slack channel: the server must have `SLACK_WEBHOOK_URL` set, the signed-in
account, `ana.demo@example.com`, in `ADMIN_EMAILS`; `serve.py` leaves the webhook empty, so use it on the AWS
demo or export both before starting):
1. As Ana, open **Lab**. In the "Slack digest" card press **Send my Slack digest now**.
2. The page says "Sent to Slack: N jobs" and shows the text that was sent. Show the message in the Slack channel:
   header "Daily digest for Ana", then "To: Ana · ana.demo@example.com · <date>", then one card per job.
3. It works once per 30 s. Without a webhook the page says "Not sent" and still shows the preview.

## Presenting from PowerPoint instead of the browser

[`AutoCV_final_deck.pptx`](AutoCV_final_deck.pptx) is the same deck as a PowerPoint with 12 slides, one per deck
slide, for a machine that cannot run the app. **Next always works:** the right arrow, Space, Page Down, a clicker or
a mouse click goes to the next slide, every time; there are no click animations to step through. Instead, each
slide's build plays by itself when the slide opens: one silent video with all its steps in order (1 to 19 s),
which stops on the final state and stays there while you talk. Slide 1 holds its title card (project, one-line
description, the five names, course and date) for 3 s before the funnel plays, and the names, course and date stay
at the top right of its final state. The live-demo slide shows the four things to watch for 4 s, then the backup
recording ([`media/demo-ana.mp4`](media/demo-ana.mp4), 2 min 21 s) at its real speed; narrate over it (the lines are
in [`SCRIPTS.md`](SCRIPTS.md)), and press Next when you are done, even if it is still playing. Speaker notes, with the
cue for each step, are on every slide. In PowerPoint use Slide Show from the start (F5). Software that does not play
embedded video (Google Slides, some Keynote and LibreOffice versions) still shows each slide's final state, because
that is the picture under the video and its poster frame.
[`AutoCV_final_deck.pdf`](AutoCV_final_deck.pdf) is the static version for D2L, one page per deck slide in its final
state, also the last fallback; the pull-request links on the Team page are clickable.

| Present from | When | Start |
|---|---|---|
| The HTML deck (best) | the laptop can run the app | `python3 docs/slides/demo/serve.py`, then the address above |
| The PowerPoint | no app, or a borrowed machine | open the `.pptx`, F5 |
| The PDF | the PowerPoint will not play | open the PDF full screen |

Rebuild both after any change to the deck (about 15 minutes; needs Chromium for Playwright, ffmpeg, python-pptx and
reportlab; the frames go to a temporary folder):

```bash
python3 docs/slides/demo/export_pptx_video.py            # all slides
python3 docs/slides/demo/export_pptx_video.py --only 8   # one slide, to a scratch copy: add --out /tmp/test
python3 docs/slides/demo/export_pptx_video.py --work /tmp/autocv --per-step --reuse   # 61-slide layout, no re-render
```

`--per-step` builds the older layout, one PowerPoint slide per deck step whose clip starts by itself
(`AutoCV_final_deck_steps.pptx`, 61 slides; not committed and not for D2L, since the course asks for 12 slides or
fewer). `--reuse` rebuilds from the frames and clips an earlier run left in `--work`.

## If something goes wrong

| Problem | Do this |
|---|---|
| EC2 is slow or down | click **Local** above the app on slide 4 (same slide on serve.py) |
| The slide says "App not running" | press **V**: the backup video (2 min 22 s, recorded Dec 8 on the current UI) plays in place |
| The demo gets stuck | press **0** to restart, or **V** for the video |
| Port 8010 or 8765 is busy | stop the old process (`lsof -i :8010`, then `kill <pid>`) and run `serve.py` again |
| No laptop or no Python | open `docs/slides/media/demo-ana.mp4` in any player |

## Files

- `docs/slides/deck.html`: the deck (12 slides); `anim/*/scene.html`: the animations;
  `presenter.html`: the presenter view
- `docs/slides/demo/`: `serve.py`, `autodemo.js` (the cursor script), `seed_demo.py`, `record.py`
  (re-records the backup video), `check_deck.py` (62 browser checks), `export_pptx_video.py` (12-slide PowerPoint and PDF)
- `docs/slides/media/demo-ana.{webm,mp4}`: the backup video
