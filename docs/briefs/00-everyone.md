# Start here — for every Latin Mafia member

You're building **AutoCV Calibrada**: a job-matching web app that brings jobs that genuinely fit to the
user instead of making them scroll job boards. Phase 1 is our course deliverable: a 12-minute presentation
plus 5 minutes of Q&A on **Thu Dec 10**, D2L submission due **Wed Dec 9 at 11:59 pm** (our target: 18:00). The
features were built Dec 3-6; what is left, item by item, is in `docs/PLAN.md` (Status column).

The repo already runs end to end with fake AI providers. Your job is to make your area real and
good, not to start from zero.

## 1. Set up (about 20 minutes)
1. Install what `docs/SETUP.md` lists for your OS (Python 3.12, Node 22, Git; Docker and Ollama are optional).
   If you're missing tools, ask your coding agent to run `python scripts/dev.py doctor` and install
   what it reports, one tool at a time, and tell you what it changed.
2. Clone the repo, then set **your own** git identity inside it:
   `git config user.name "Your Name"` and `git config user.email "you@example.com"`. Your commits
   must be yours; the course checks Git history against the contributions slide.
3. Run it, one of two ways:
   - **With Docker (preferred, same as the cloud):** `cp .env.example .env` → `python scripts/dev.py up`
     → open http://localhost
   - **Without Docker (for coding with hot reload, or if Docker won't install):** `python scripts/dev.py setup`
     → `python scripts/dev.py db` → `python scripts/dev.py dev` → open http://localhost:5173
4. Click "Continue as Ana (demo)". You should see the Radar. The live team deployment is at the URL
   Alejandro posts in the group chat.
5. `python scripts/dev.py test` must pass before you change anything.

## 2. Choose your LLM (all options use the same code)
| Option | Put in your `.env` |
|---|---|
| No model, just build (default) | `LLM_PROVIDER=fake` |
| Small local model (no GPU) | install Ollama, `ollama pull qwen3:1.7b` (or `qwen3:0.6b`), then `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:1.7b`, `LLM_BASE_URL=http://localhost:11434/v1` |
| Your own API key | `LLM_PROVIDER=openai_compat`, `LLM_BASE_URL=…`, `LLM_MODEL=…`, `LLM_API_KEY=…` (Groq and Gemini have free tiers) |
| Your coding CLI as the model | `LLM_PROVIDER=cli`, `LLM_CLI_COMMAND="claude -p"` (or your tool's equivalent) — slow, dev only |

Never commit `.env`. Never put a real CV or real personal data in the repo; use the synthetic fixtures.

## 3. How we work
- Read, in this order: `README.md`, `docs/PLAN.md`, `docs/CONTRACTS.md`, `docs/ARCHITECTURE.md`,
  `docs/KNOWN_ISSUES.md`, then your own brief in `docs/briefs/`.
- **One branch per small feature**: `feat/<area>-<thing>`. Open a PR early, keep it small, never push
  to `main`. CI must be green. Each PR includes what changed, how you tested it (paste real output),
  a screenshot for UI changes, and, if you touched a prompt, scorer, model or retrieval setting,
  the before/after table from `python scripts/dev.py eval`.
- **Review ring:** Alejandro reviews Carlos, Carlos → Lili, Lili → Brayan, Brayan → David,
  David → Alejandro. Contract changes also need the contract owner (see `docs/CONTRACTS.md`).
- Stay inside your folders. Shared contracts (`backend/app/models.py`, `schemas.py`, `ml/contracts.py`,
  `ai/contracts.py`, `ingest/contracts.py`, `evals/contracts.py`, fixtures) change only in small,
  additive PRs reviewed by the owner.
- Build against fixtures and fake providers; never wait on a teammate. If you're blocked, say so in the
  group chat with the exact error.
- Turn off "Co-authored-by" AI trailers in your tool's settings. Add one line to `AI_USE.md` about the
  tools you used and one case where the AI was wrong and how you caught it.
- Understand what your agent writes. In the demo Q&A, anyone can be asked about any file.

## 4. Your agent's first message
Paste this, replacing `<you>`:

> You are working in the AutoCV Calibrada repo. Read AGENTS.md, README.md, docs/PLAN.md,
> docs/CONTRACTS.md, docs/ARCHITECTURE.md, docs/KNOWN_ISSUES.md and docs/briefs/<you>.md. Run
> `python scripts/dev.py test` and tell me the result. Then propose a plan for my first PR (at most
> 10 lines) and wait for my OK before coding. Stay inside my folders, follow the contracts, use the
> fake providers for tests, and never commit secrets or add AI co-author trailers.

## 5. Everyone's shared chores
- **Your presentation issue, due Tue Dec 8:** Lili #45, David #46, Brayan #47, Carlos #48. At least 2 merged
  PRs of your own, a short write-up, and the hardest-problem answers. The contributions slide is checked
  against the Git history. Brayan's remaining work is listed in `docs/briefs/brayan-pending.md`, Lili's in `docs/briefs/lili-pending.md`, Carlos's in `docs/briefs/carlos-pending.md`.
  against the Git history. Brayan's remaining work is listed in `docs/briefs/brayan-pending.md`, David's in
  `docs/briefs/david-pending.md`.
- **Labels:** 40 job/profile pairs each, using the sheet and 1-page rubric in `data/labels/`. Label **blind**:
  don't look at any score. Not done yet; the matching numbers on real labels wait for them.
- Your README section, your slide (12-13 slides in total) and speaking part, your `AI_USE.md` line.
- Rehearsals Tue Dec 8 and Wed Dec 9.

## 6. What's out of scope for Phase 1
Auto-apply and browser automation, email tracking, the learning module, market insights, payments,
LinkedIn scraping. These are later phases (see `docs/PLAN.md`). If your agent starts building one,
stop it.
