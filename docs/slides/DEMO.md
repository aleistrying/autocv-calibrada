# Presentation day: deck + live demo

One command starts everything the deck needs. Nothing goes to the network: fake AI, no keys, no Slack,
no Google login.

## Before the class (5 minutes)

```bash
cd autocv-calibrada
git pull                              # main, with the latest UI
python3 docs/slides/demo/serve.py     # builds the app, seeds the demo data, starts it
```

Then open **http://localhost:8765/slides/deck.html** in the browser, full screen (F11).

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

The arrow keys move through the slides and each animation's steps. On slide 5 (Live demo):

| Key | Action |
|---|---|
| A | start the auto-demo (stops after each step) |
| → / ← | next step / back one step |
| P | pause or resume (demo or video) |
| 0 | restart from zero (resets Ana's data, about 3 s) |
| M | switch between step mode and play-through (4.5 s per stop) |
| V | backup video (drag the timeline; ←/→ jump 5 s when the video has focus) |
| Esc | give focus back to the deck |
| M (on the Slack slide) | sound on or off |

Buttons on the slide do the same: Live, Auto demo, Backup video, Back, Restart, Mode, Next.

What the auto-demo shows, as Ana:
1. A short feed: cards with three checkmark reasons.
2. "Needs your answer: do you hold PMP?" quotes the posting; "Yes, I hold it" makes the job Eligible.
3. The assistant answers "Which jobs match me in Ottawa?" with its sources.
4. "Save the Insurance Data Analyst job" becomes a proposal; nothing changes until Approve.

## If something goes wrong

| Problem | Do this |
|---|---|
| The slide says "App not running" | press **V**: the backup video (2 min 16 s, recorded on the current UI) plays in place |
| The demo gets stuck | press **0** to restart, or **V** for the video |
| Port 8010 or 8765 is busy | stop the old process (`lsof -i :8010`, then `kill <pid>`) and run `serve.py` again |
| No laptop or no Python | open `docs/slides/media/demo-ana.mp4` in any player |

## Files

- `docs/slides/deck.html`: the deck (13 slides); `anim/*/scene.html`: the animations
- `docs/slides/demo/`: `serve.py`, `autodemo.js` (the cursor script), `seed_demo.py`, `record.py`
  (re-records the backup video), `check_deck.py` (45 browser checks)
- `docs/slides/media/demo-ana.{webm,mp4}`: the backup video
