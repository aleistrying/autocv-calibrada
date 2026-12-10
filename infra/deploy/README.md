# Deploy runbook: one EC2 instance (ca-central-1)

Result: `https://<public-ip>.sslip.io` serving the app with automatic HTTPS (Caddy + Let's
Encrypt), PostgreSQL + pgvector in a container, demo login on. About 30 minutes the first time.
Cost: a t3.small is roughly USD 0.02/hour plus ~USD 2/month for a 20 GB disk; stop it when idle.

## Demo day: one command (`demo_day.sh`)

Sections 1-3 below by hand take about 30 minutes. `infra/deploy/demo_day.sh` does the same with the AWS CLI:
a t3.small in ca-central-1, Ubuntu 24.04, 20 GB gp3, 2 GB swap and Docker from user-data, a security group with
SSH from your current IP only and 80/443 open, an optional Elastic IP, and the tags `Name=calibrada-demo`,
`Project=autocv-calibrada`, `Purpose=demo-day`. It ships the committed code (`git archive`) and your `.env` over
SSH, runs `docker compose up -d --build` and prints the `sslip.io` URL. Secrets never go into user-data, which
anyone with console access can read.

### Prerequisites

- **AWS CLI v2** (`aws --version` starts with `aws-cli/2`), plus `git`, `ssh`, `curl`, `python3`.
- **A personal AWS profile**, never the default one: `aws configure --profile personal` (access keys) or
  `aws sso login --profile personal` (after `aws configure sso --profile personal`). The script **refuses to run**
  without `AWS_PROFILE` (or `--profile NAME`) and refuses the profile `default` unless `ALLOW_DEFAULT_PROFILE=1`.
- `infra/deploy/demo.env` filled in (see the pre-flight checklist below).
- Before every create the script prints the **account id** and asks you to type `yes` (`YES=1` skips it).

### Commands

```bash
export AWS_PROFILE=personal                       # or put it in front of each command
aws sts get-caller-identity --profile personal    # check that the account id is YOURS

infra/deploy/demo_day.sh plan         # read-only checks + AWS --dry-run of every create call; launches nothing
AWS_PROFILE=personal infra/deploy/demo_day.sh reserve-ip   # allocate (or find) the tagged Elastic IP, print its URL; no instance
AWS_PROFILE=personal infra/deploy/demo_day.sh test-cycle   # REHEARSAL: up -> /health -> smoke -> destroy (~15 min, cents)
AWS_PROFILE=personal infra/deploy/demo_day.sh up           # demo day: launch (or start again) and deploy; re-run = redeploy
AWS_PROFILE=personal infra/deploy/demo_day.sh smoke        # curl /health, the frontend and /slides/deck.html; non-zero on failure
AWS_PROFILE=personal infra/deploy/demo_day.sh status       # state, URL, estimated cost since the last start
AWS_PROFILE=personal infra/deploy/demo_day.sh down         # stop; KEEPS the Elastic IP (disassociated): disk + IP still billed
RELEASE_EIP=1 AWS_PROFILE=personal infra/deploy/demo_day.sh down   # stop and release the Elastic IP too (the URL changes)
AWS_PROFILE=personal infra/deploy/demo_day.sh destroy      # after the presentation: type the name; deletes and verifies
AWS_PROFILE=personal infra/deploy/demo_day.sh ship-db ~/autocv-local/demo_snapshot.dump   # restore a pre-built database
```

`test-cycle` has a trap: destroy runs on success, on any error and on Ctrl-C, then it verifies that nothing tagged
`Project=autocv-calibrada` remains (instances, volumes, Elastic IPs, security groups, key pairs, snapshots). If it
prints `FATAL: destroy did not finish cleanly`, run `destroy` by hand. Everything the script creates carries the tags
`Name=calibrada-demo`, `Project=autocv-calibrada`, `Purpose=demo-day`, `ManagedBy=demo_day.sh`; `destroy` finds
resources by the `Project` tag, so it also removes strays from an interrupted run.

Other settings are environment variables at the top of the script (`REGION`, `INSTANCE_TYPE`, `USE_EIP=0`,
`ENV_FILE`, `GIT_REF`, `SMOKE_URL`, `DB_SNAPSHOT`, `RELEASE_EIP`). `up` re-opens SSH for your current IP each time, so it works from home and from school.
On Windows use WSL.

### A fixed address: reserve the Elastic IP once, keep it across `down`

The Elastic IP is what keeps `https://<ip-with-dashes>.sslip.io` (the deck's EC2 link, the Google origin, Caddy's
certificate) the same from one `up` to the next. `reserve-ip` allocates it with the same tags as everything else
(`Name=calibrada-demo`, `Project=autocv-calibrada`) and prints the URL, with no instance; run again, it only prints.
`up` finds the tagged IP and associates it, so the instance lands on that URL. `down` stops the instance and
disassociates the IP but keeps it; `RELEASE_EIP=1 ... down` releases it as well, and `destroy` always releases it.

Cost of keeping it: a public IPv4 is billed USD 0.005/h whether or not it is attached (about USD 0.12/day, USD 3.60
a month), so release it (`destroy`) once the presentation is over. `status` shows whether it is kept or associated.

```bash
AWS_PROFILE=personal infra/deploy/demo_day.sh reserve-ip
#   elastic IP: eipalloc-... 16.54.36.177
#   URL:        https://16-54-36-177.sslip.io
#   deck:       https://16-54-36-177.sslip.io/slides/deck.html
```

### The deck on the server

Caddy also serves the presentation from the app's origin, at `https://<ip-with-dashes>.sslip.io/slides/deck.html`, so
its Live demo slide embeds the EC2 app and the auto demo can drive it (a browser only allows that from one origin).
`docker-compose.yml` mounts `docs/slides` read-only into the caddy container, and `infra/Caddyfile` serves only what
the deck loads (`deck.html`, `presenter.html`, `anim/`, `media/`, `demo/autodemo.js`); everything else under
`/slides/` is a 404. The server has no data reset: `POST /demo/reset` answers 404 `demo_reset_unavailable`, and the
deck then runs the auto demo on Ana's data as it is (a second run or a step back needs the local deck). The deck's
Local / EC2 switch, on the Live demo slide, opens the same slide on `http://localhost:8765` (serve.py) or on the EC2
URL (`?ec2=<url>` sets another one).

### A pre-built database: embeddings paid for once, on the laptop

With `EMBED_PROVIDER=bedrock_titan` every new text is one Titan call. The app keeps every vector it computes in the
`embedding_cache` table (key: model, size, sha256 of the text; no text stored), so build the database once on the
laptop with the server's embedder and copy it over whole; the server then embeds only the assistant's questions.

```bash
# 1. Build: throwaway pgvector container, migrations, demo users + fixtures, your postings, rescore, pg_dump -Fc.
#    Embedder and LLM settings are read by name from demo.env, so the vectors match the server's (Titan 1024).
AWS_PROFILE=<bedrock profile> python scripts/db_snapshot.py build --out ~/autocv-local/demo_snapshot.dump \
    --local-postings ~/autocv-local/my_postings.jsonl          # or LOCAL_POSTINGS_JSONL; --llm fake = no LLM calls
# 2. Ship: copy over SSH, pg_restore --clean in one transaction (on error nothing changes), restart the api.
AWS_PROFILE=personal infra/deploy/demo_day.sh ship-db ~/autocv-local/demo_snapshot.dump
#    or in one go:  DB_SNAPSHOT=~/autocv-local/demo_snapshot.dump AWS_PROFILE=personal infra/deploy/demo_day.sh up
```

Re-running `build` reuses the previous dump's cached vectors, so only new postings are embedded (and the LLM's disk
cache skips repeated extractions). `smoke` prints the active postings and the cached embeddings per model, e.g.
`amazon.titan-embed-text-v2:0:1024=1873`. Rebuild within a day or two of the demo: fixture dates are set relative
to the build day. The dump holds postings and vectors only (no secrets), is git-ignored (`*.dump`) and must stay
outside the repository. `EMBED_CACHE=auto` (on for every embedder except `fake`) controls the table.

### Amazon Bedrock on the server (no keys)

Set these in `infra/deploy/demo.env` (no `AWS_*` keys: the script refuses an env file that has them):

```
LLM_PROVIDER=bedrock
LLM_MODEL=amazon.nova-micro-v1:0          # or global.amazon.ergo-1.0 (reasoning model, slower)
BEDROCK_REGION=us-east-1                  # Nova Micro is only in us-east-1; Ergo: ca-central-1
EMBED_PROVIDER=fastembed                  # or bedrock_titan (+ EMBED_DIM=1024), then the image needs no model download
DEMO_LOGIN=true                           # the smoke test signs in as Ana
```

`up` then creates the IAM role and instance profile `calibrada-demo-bedrock` (tag `Project=autocv-calibrada`) whose
only permissions are `bedrock:InvokeModel`, `InvokeModelWithResponseStream` and `Converse*` on the configured
model or inference-profile ids (and Titan V2 when `EMBED_PROVIDER=bedrock_titan`), attaches it to the instance and
sets the metadata hop limit to 2 so the API container can read the role's credentials. The profile you run the
script with needs IAM permission to create roles and instance profiles (`plan` prints the ARNs the role would get).
`smoke` then signs in as Ana and asks the assistant one question; `ai OK` proves the instance role reaches Bedrock.
`destroy` detaches and deletes the profile and role and lists anything still tagged `Project=autocv-calibrada`
(IAM role and instance profile included). After `up`, switching the embedder needs `docker compose exec api python
scripts/reembed.py` on the server (vectors record which embedder made them and are never mixed).

### Redaction second pass on the server

`demo_day.sh` writes `REDACT_SECOND_PASS=llm`, `REDACT_LLM_PROVIDER=bedrock`, `REDACT_LLM_MODEL=ca.amazon.nova-lite-v1:0`
and `REDACT_BEDROCK_REGION=ca-central-1` into the server's `.env` (override the model/region in `demo.env`, e.g.
`amazon.nova-micro-v1:0` in us-east-1, or `REDACT_SECOND_PASS=off`) and adds that model to the instance role's
invoke-only policy. No local model, so the instance stays a **t3.small**. The raw CV text goes to Bedrock in your own
AWS account and to nothing else; on any error or timeout (`REDACT_LLM_TIMEOUT_S`, 8 s) the rules-only result is used
and a warning with no text is logged. `/health` shows `redaction: rules+llm` or `rules (llm unavailable)`.
Measured on the 50 synthetic CVs: Nova Lite (ca) 100% PII / 99% names, 0 must-keep damage, p50 405 ms, about
USD 0.00005 per CV (docs/EXPERIMENTS.md, evals/runs/redaction/).

### Cost of demo day

On-demand prices in ca-central-1 (checked 2026-12-06): t3.small USD 0.0232/h, public IPv4 USD 0.005/h, gp3
USD 0.088 per GB-month. Launched the evening before and destroyed after the presentation (about 30 hours):

| Item | Hours | Cost |
|---|---|---|
| t3.small (CPU credits "standard", so no burst surcharge) | 30 | USD 0.70 |
| Elastic IP / public IPv4 | 30 | USD 0.15 |
| 20 GB gp3 disk | 30 | USD 0.07 |
| **Total AWS** | | **about USD 0.92** (USD 0 on the AWS Free plan's credits) |

Left running by mistake for a month it would be about USD 22. A kept Elastic IP with the instance stopped (`down`) is
USD 0.005/h, about USD 0.12/day. The LLM key is separate: see the pre-flight list.

### Pre-flight checklist (the day before)

1. **Right account.** `aws sts get-caller-identity --profile personal` shows the account that should pay; the script prints it and asks again.
   The budget alarm from section 5 exists.
2. **Server `.env`.** `cp .env.example infra/deploy/demo.env` (that path is git-ignored) and set:
   `JWT_SECRET` (`openssl rand -hex 32`), `POSTGRES_PASSWORD` (`openssl rand -hex 16`), `APP_ENV=prod`,
   `DEMO_LOGIN=true` (the professor clicks "Continue as Ana"), `ADMIN_EMAILS=<your email>` (only these
   accounts see the Lab and can start an ingest run), `GOOGLE_CLIENT_ID`, the LLM block below, and `LLM_RATE_LIMIT_PER_HOUR=30`,
   `LLM_RATE_LIMIT_GLOBAL_PER_DAY=500`. Leave `SITE_ADDRESS` and `CORS_ORIGINS` alone: the script writes them,
   and it always writes `DEV_MODE=false` (to show the Lab in the presentation, sign in with an `ADMIN_EMAILS` account).
   **Public demo guardrails:** append `infra/deploy/demo.env.example` to `demo.env` (rate limits, per-user AI quotas,
   guest-signup caps, upload limits, read-only Ana and Ben, `LLM_KILL_SWITCH`). To stop all paid calls mid-demo,
   set `LLM_KILL_SWITCH=true` in the server's `.env` and restart the api container.
3. **LLM key with a spend cap.** Either a provider's free plan with no card on file (it cannot bill you), or a
   paid key with a monthly budget set in the provider's console (OpenAI: Settings > Limits; Anthropic: Console >
   Limits). `LLM_FAKE_WITHOUT_KEY=true` keeps the app working on the fake provider if the key is left empty.
4. `AWS_PROFILE=personal infra/deploy/demo_day.sh plan`, then one `test-cycle` rehearsal: every line says `ok` and it ends `test-cycle: PASS`.
5. `infra/deploy/demo_day.sh up`, then copy the printed URL.
6. **Google origin.** Google Cloud console > APIs & Services > Credentials > the Web client > Authorized
   JavaScript origins > add the printed `https://<ip-with-dashes>.sslip.io`. With the Elastic IP it never changes.
7. **Demo users are seeded** on the first start (`SEED_ON_START=true`): Ana and Ben and the fixture catalog. For
   the real catalog, set `INGEST_LIVE=true` and press "Run now" in the Lab once (slow on a free LLM key), or
   ship a pre-built database: `demo_day.sh ship-db <dump>` (section "A pre-built database" above).
8. **Smoke test** from your laptop:
   ```bash
   H=https://<ip-with-dashes>.sslip.io
   curl -fsS $H/health                                     # "status":"ok", "db":"postgresql"
   curl -fsS $H/v1/auth/config                             # demo_login true, your client id
   T=$(curl -fsS -X POST $H/v1/auth/demo -H 'content-type: application/json' -d '{"user":"ana"}' \
       | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
   curl -fsS $H/v1/jobs/feed -H "Authorization: Bearer $T" | head -c 300
   ```
   Then open the URL on a phone (another network) and sign in with Google once.

### Shutdown checklist (after the presentation)

1. Optional backup: `ssh -i ~/.ssh/calibrada-demo.pem ubuntu@<ip> 'cd autocv && sudo docker compose -f
   infra/docker-compose.yml exec -T db pg_dump -U calibrada calibrada' > demo-day.sql`.
2. `AWS_PROFILE=personal infra/deploy/demo_day.sh destroy` (type the name). It terminates the instance (the disk goes
   with it), releases the Elastic IP, deletes the security group and the key pair, and verifies that nothing tagged
   `Project=autocv-calibrada` is left (non-zero exit if something is).
3. `AWS_PROFILE=personal infra/deploy/demo_day.sh status` prints "no calibrada-demo instance" and no Elastic IP
   (`down` alone keeps the Elastic IP; only `destroy` or `RELEASE_EIP=1 ... down` releases it).
4. EC2 console, ca-central-1: Instances, Volumes, Elastic IPs and Snapshots are empty of `calibrada-demo`.
5. Remove the sslip.io origin from the Google OAuth client; revoke or lower the LLM key's limit.
6. Billing > Bills the next day: EC2 charges stop at the destroy time.

## Free options (checked 2026-12-06)

| Option | What you get free | Runs this app? | Catch |
|---|---|---|---|
| **AWS Free plan** (accounts created on or after 2025-07-15) | USD 100 sign-up credit + up to USD 100 more from activities; **no charges on the Free plan** | yes: EC2 **t3.small** (x86) or **t4g.small** (ARM) + Docker Compose, this runbook | ends after **6 months or when credits run out**, whichever is first; then the account closes unless upgraded to the Paid plan (content kept 90 days) |
| **Oracle Cloud Always Free** | Ampere A1: **2 OCPU + 12 GB RAM total**, 200 GB block storage, no end date | yes: ARM VM, [section below](#free-alternative-oracle-cloud-always-free-arm) | idle instances (7 days under 20 % CPU, network and memory) may be reclaimed |

AWS for the course demo (Dec 10), Oracle A1 as the long-term free home. For a free public test without a VM
(Render + Neon, no card): [FREE_PUBLIC_TEST.md](FREE_PUBLIC_TEST.md). Accounts created before
2025-07-15 are on the Legacy Free Tier (750 h/month of t2.micro, or t3.micro where t2 is missing): a
t3.small there is billed.

Sources: [AWS Free Tier](https://aws.amazon.com/free/) ·
[AWS Billing guide: choosing a plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) ·
[EC2 Free Tier instance types](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) ·
[Legacy Free Tier FAQ](https://aws.amazon.com/free/legacy/free-tier-faqs) ·
[Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

## 1. Create the instance

1. AWS console, region **Canada (Central) ca-central-1** > EC2 > Launch instance.
2. AMI **Ubuntu Server 24.04 LTS** (x86_64), type **t3.small** or larger (2 GB RAM; use t3.medium
   with the Ollama profile), storage 20 GB gp3, create/download a key pair. For **t4g.small** pick the
   Ubuntu **arm64** AMI; the images build for arm64 (see the Oracle section).
3. Security group: **SSH 22 from My IP only**, **HTTP 80** and **HTTPS 443** from anywhere.
4. Optional but recommended: allocate an **Elastic IP** and associate it, so the address (and the
   `sslip.io` hostname and Google origin) survives stop/start. A stopped instance with an attached
   Elastic IP is billed a small hourly fee; release it when the course ends.

## 2. Prepare the server

```bash
ssh -i calibrada.pem ubuntu@<public-ip>

# 2 GB swap: npm/pip builds and Postgres need it on small instances
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Docker (official convenience script) + compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu && exit        # log out and back in so the group applies
```

## 3. Configure and start

```bash
ssh -i calibrada.pem ubuntu@<public-ip>
git clone <repo-url> autocv-calibrada && cd autocv-calibrada
cp .env.example .env
nano .env
```

Set at least (dashes or dots both work in sslip.io: `3-98-12-34.sslip.io`):

```
SITE_ADDRESS=<public-ip>.sslip.io
CORS_ORIGINS=https://<public-ip>.sslip.io
JWT_SECRET=<output of: openssl rand -hex 32>
POSTGRES_PASSWORD=<output of: openssl rand -hex 16>
DEMO_LOGIN=true
ADMIN_EMAILS=<your email, if you use Google sign-in>
LLM_PROVIDER=openai_compat                       # free tier, e.g. Groq or Gemini (docs/SETUP.md §3)
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.1-8b-instant
LLM_API_KEY=<your key>
INGEST_LIVE=true                                 # fetch the boards in ingest/sources.yaml (~460 postings)
```

With `INGEST_LIVE=true` each "Run now" or scheduled run fetches the public boards, saves the raw payloads in
the `api_var` volume (`var/raw/<day>/`) and extracts requirements for new postings only (cached by content
hash). On a free-tier key the first run is slow because of rate limits; reuse the seeded DB instead when you can.

Or a local model on the instance (t3.medium or larger, slow on CPU):
`LLM_PROVIDER=ollama`, `LLM_BASE_URL=http://ollama:11434/v1`, `LLM_MODEL=qwen3:1.7b`, and add
`--profile ollama` to the commands below, then `docker compose ... exec ollama ollama pull qwen3:1.7b`.

```bash
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
docker compose -f infra/docker-compose.yml --env-file .env ps        # api and db should say (healthy)
curl -s https://<public-ip>.sslip.io/health
```

The first start runs migrations and seeds Ana, Ben and the fixture catalog (idempotent; set
`SEED_ON_START=false` once you have real data). Caddy needs ports 80 and 443 open to get the
certificate; `docker compose ... logs caddy` shows the ACME result.

## 4. Google sign-in on the server

The app only needs `GOOGLE_CLIENT_ID` (no client secret, no redirect URI). The OAuth client already
lists `http://localhost:5173` and `http://localhost`; the deployed origin must be added too:

1. Google Cloud console > APIs & Services > **Credentials** > the Web OAuth client.
2. **Authorized JavaScript origins** > Add URI > `https://<public-ip>.sslip.io` (exact scheme + host,
   no path, no trailing slash, same dashes/dots as `SITE_ADDRESS`) > Save.
3. `GOOGLE_CLIENT_ID=<...>.apps.googleusercontent.com` in `.env`, then `up -d` again.

"Error 400: origin_mismatch" means step 2 is missing or the origin differs (new IP after a stop/start
without an Elastic IP, or http vs https). Demo login keeps working regardless. More: docs/SETUP.md §4.

## 5. Budget alarm (do this first day)

AWS console > Billing and Cost Management > **Budgets** > Create budget > "Monthly cost budget",
amount e.g. USD 10, email alerts at 50 %, 80 % and 100 % (actual) and 100 % (forecasted).

## 6. Update

```bash
cd autocv-calibrada && git pull
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
docker image prune -f                        # free disk from old images
```

Migrations run automatically when the api container starts.

## 7. Stop to save money

- Stop the app only: `docker compose -f infra/docker-compose.yml --env-file .env down` (data stays
  in volumes; `down -v` deletes it).
- Stop the instance (EC2 > Instance state > Stop): no compute charge while stopped, disk still billed.
  Without an Elastic IP the public IP changes on start: update `SITE_ADDRESS`, `CORS_ORIGINS` and
  the Google origin.
- Backups: `docker compose ... exec -T db pg_dump -U calibrada calibrada > backup.sql`.

## Free alternative: Oracle Cloud Always Free (ARM)

An Ampere A1 VM (`VM.Standard.A1.Flex`, Ubuntu 24.04 **aarch64**) costs nothing. Always Free is
**2 OCPU and 12 GB RAM in total** across all A1 instances (it used to be 4 OCPU / 24 GB), plus 200 GB of
block storage; checked on Oracle's
[Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
page on 2026-12-06. One VM with all of it fits the app, and qwen3:1.7b on CPU should fit in 12 GB (not
measured on A1). Oracle may reclaim an instance that is idle for 7 days. The same steps apply (open 80/443 in both the VCN security list and the
instance firewall: `sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT`). The images
must build for **linux/arm64**: the Dockerfiles only use multi-arch base images
(`python:3.12-slim`, `node:22-alpine`, `caddy:2-alpine`, `pgvector/pgvector:pg16`) and
dependencies with arm64 wheels, and the `docker-arm64` CI job checks it on every push to main.
Keep it that way when adding dependencies.
