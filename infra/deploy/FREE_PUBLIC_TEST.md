# Free public test: Render + Neon, private behind Google sign-in

Goal: a link people can try for free, open only to invited Google accounts at first. Terms below were checked
on 2026-12-06 on each provider's own pages (links at the end); free tiers change often, so re-check before
relying on one.

## Options for this app

This app is one FastAPI process, a static React build, and PostgreSQL with pgvector (SQLite works too, but a
free host's disk is wiped on every restart, so SQLite would lose every account). The frontend calls the API on
the same origin (`/v1/...`), so the simplest host runs both in one container.

| Option | Free compute | Sleeps? | Database | Card needed? | Fits this app? |
|---|---|---|---|---|---|
| **Render** free web service | 512 MB RAM, 0.1 CPU, 750 h/month per workspace | after **15 min** idle; ~**1 min** to wake | free Postgres 1 GB, **deleted 30 days** after creation (+14-day grace) | no (Render's docs; some users report a verification prompt) | **yes**: one Docker container, measured 130-200 MB RAM |
| **Neon** free Postgres | 100 CU-hours/month per project, 1 GB storage | compute pauses after **5 min** idle; wakes in under a second | pgvector included | **no** | **yes**, as the database for any host |
| **Supabase** free Postgres | 500 MB, 2 projects | project **pauses after 7 days** without activity (manual restore) | pgvector included | no | yes, but the 7-day pause bites a quiet test |
| **Oracle Cloud** Always Free | Ampere A1: 2 OCPU + 12 GB RAM total, 200 GB disk | never sleeps; idle VMs may be reclaimed | run Postgres on the VM | **yes** (verification, not charged) | yes, runbook in [README.md](README.md); A1 capacity is often unavailable |
| **Fly.io** | USD 5/month of usage **only with a card**; USD 1 one-time without one | no (machines can auto-stop) | Managed Postgres from USD 4/month | **yes** for anything lasting | not free without a card |
| **Hugging Face Spaces** (Docker) | CPU Basic 2 vCPU / 16 GB, non-persistent disk | sleeps when unused | external | Docker Spaces now **need a PRO plan** to create | **no** for a free account |
| **Koyeb** | one free instance: 512 MB, 0.1 vCPU, Frankfurt or Washington | scales to zero after **1 h** idle | Postgres "Free 5h" of compute | **yes**: recent reports and the pricing FAQ say a card (with a USD 29 hold) is required at signup | technically yes, but not card-free |
| **Vercel** Hobby / **Cloudflare Pages** | static frontend, generous limits | no sleep (static) | none | Cloudflare: no; Vercel Hobby is non-commercial only | **frontend only**: the API still needs a host, and the app would need an `/v1` proxy or a CORS + API-URL change |

## Recommendation: Render (one container) + Neon (Postgres + pgvector)

- **No card on either.** Nothing can bill by accident.
- **The data survives.** Neon's free database has no expiry; Render's own free Postgres is deleted after 30 days.
- **Same code, one container.** `infra/Dockerfile.single` builds the React app and serves it from the API
  process (`infra/single_app.py`), so the frontend keeps calling `/v1` on its own origin: no CORS, no frontend
  change. Measured locally under a 512 MB limit: 130-200 MB after start-up and three `/v1/analyze` calls.
- **The cost is the cold start.** After 15 idle minutes Render sleeps; the next visitor waits about a minute
  (Render shows a loading page), and Neon adds under a second. Fine for testers, not for a live demo: demo day
  uses EC2 (`demo_day.sh`).

Known limits of this setup (written down so nobody is surprised):
- The container's disk is wiped on every sleep or deploy: uploaded CV files and the LLM response cache are lost.
  Extracted facts, applications and matches live in Neon and stay.
- The rate-limit counters live in memory, so a sleep resets them. The hard cap on money is the LLM key's own
  limit (below), not these counters.
- `EMBED_PROVIDER=fake`: 512 MB leaves no room for fastembed. Retrieval in the assistant is weaker than locally.
- No scheduler: the service sleeps, so the daily ingest does not run. The catalog is the seeded fixture set
  unless you restore a dump into Neon (below).

## Steps the owner does (accounts, keys, OAuth)

1. **Neon** (sign up with GitHub or Google, no card): create a project in **AWS us-east-2 (Ohio)**, Postgres 16
   or newer. Copy the connection string and change its start from `postgresql://` to `postgresql+psycopg://`
   (keep `?sslmode=require`). The first deploy runs the migrations, which create the `vector` extension.
2. **Google OAuth** (Google Cloud console > Google Auth Platform):
   - Audience: publishing status **Testing**, add each tester under **Test users** (up to 100). That is a second
     fence; the one the app enforces is `ALLOWED_EMAILS`.
   - Clients > the Web client > Authorized JavaScript origins: add `https://autocv-calibrada.onrender.com` (or the
     URL Render gives you).
3. **LLM key with a spend cap**: a provider's free plan with no card on file (it cannot bill you), or a paid key
   with a monthly budget in the provider's console. Or no key at all: `LLM_FAKE_WITHOUT_KEY=true` makes the app
   use the deterministic fake provider instead of failing.
4. **Render** (sign up with GitHub, no card): New > **Blueprint** > pick this repository; Render reads
   `render.yaml`. Fill in the `sync: false` values when asked:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | the Neon string from step 1 |
   | `GOOGLE_CLIENT_ID` | `<...>.apps.googleusercontent.com` (never committed) |
   | `ALLOWED_EMAILS` | `you@gmail.com,friend@gmail.com,@mylambton.ca` (emails and/or whole domains) |
   | `ADMIN_EMAILS` | your email |
   | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | the provider from step 3 (empty key = fake provider) |

   Render generates `JWT_SECRET`. Deploys are manual (`autoDeploy: false`): Manual Deploy > Deploy latest commit.
5. **Check it:** `curl -fsS https://autocv-calibrada.onrender.com/health` (wait out the first cold start), then
   sign in with an invited account, and once with an account that is not on the list: it must see
   "This account is not on the invite list yet."
6. Optional, real postings instead of fixtures: dump the demo-day database (shutdown checklist in
   [README.md](README.md)) and restore it into Neon with `psql "<neon string with postgresql://>" < demo-day.sql`.

## What "private until logins" means in the code

| Setting | Effect | Default |
|---|---|---|
| `DEMO_LOGIN=false` | no "Continue as Ana/Ben" button, `/v1/auth/demo` returns 403, and existing demo sessions stop working | `false` (since fix/backend-known-issues; `.env.example` sets `true` for local work) |
| `ALLOWED_EMAILS` | Google sign-in only for these emails or `@domains`; checked at sign-in **and on every request**, so removing someone signs them out at once | empty = any verified Google account |
| `LLM_RATE_LIMIT_PER_HOUR` | AI requests per user per rolling hour on `/v1/analyze`, `/v1/analyze/source`, `/v1/profile/cv` and `/v1/agent/ask`; over it: 429 `rate_limited` | `0` = off |
| `LLM_RATE_LIMIT_GLOBAL_PER_DAY` | the same, for everyone together per rolling 24 h | `0` = off |
| `LLM_FAKE_WITHOUT_KEY=true` | `openai_compat` with an empty `LLM_API_KEY` uses the fake provider | `false` |
| `ADMIN_EMAILS` | who may start an ingest run and see the Lab and LLM stats | empty = nobody when `DEV_MODE=false` |
| `DEV_MODE=false` | no Lab, no per-scorer numbers or raw posting text in API responses (`render.yaml` pins it) | `false` |

Tests: `tests/integration/test_public_access.py`.

## Opening it to everyone later

1. Empty `ALLOWED_EMAILS` (any verified Google account can sign in) and keep `ADMIN_EMAILS` set.
2. Google Auth Platform > Audience > **Publish app** (Production). With only the basic scopes (email, profile,
   openid) Google does not require verification, but it asks for a privacy policy and terms URL and an app
   logo review may apply; write the privacy page first (what is stored, how to delete an account).
3. Lower `LLM_RATE_LIMIT_PER_HOUR`, set a real `LLM_RATE_LIMIT_GLOBAL_PER_DAY`, and keep the provider's
   monthly budget; check the Lab's LLM stats weekly.
4. Decide the sleep: a paid Render instance (no sleep, more RAM for fastembed) or the Oracle A1 VM.
5. Optionally `DEMO_LOGIN=true` again so visitors can try Ana's data without an account.
6. Beyond a handful of users, follow [docs/CLOUD_PLAN.md](../../docs/CLOUD_PLAN.md) (shared rate limits,
   workers, managed Postgres).

Sources (checked 2026-12-06): [Render free instances](https://render.com/docs/free) ·
[Render Postgres extensions](https://render.com/docs/postgresql-extensions) ·
[Neon pricing](https://neon.com/pricing) · [Supabase pricing](https://supabase.com/pricing) ·
[Oracle Free Tier](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm) ·
[Fly.io pricing](https://docs.fly.io/about/pricing) ·
[Hugging Face Spaces overview](https://huggingface.co/docs/hub/spaces-overview) ·
[Koyeb instances](https://www.koyeb.com/docs/reference/instances) ·
[Koyeb pricing FAQ](https://www.koyeb.com/docs/faqs/pricing) ·
[Free tiers side by side, Sep 2026](https://flaviocopes.com/hosting-free-tiers/).
