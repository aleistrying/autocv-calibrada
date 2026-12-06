# Deploy runbook: one EC2 instance (ca-central-1)

Result: `https://<public-ip>.sslip.io` serving the app with automatic HTTPS (Caddy + Let's
Encrypt), PostgreSQL + pgvector in a container, demo login on. About 30 minutes the first time.
Cost: a t3.small is roughly USD 0.02/hour plus ~USD 2/month for a 20 GB disk; stop it when idle.

## Free options (checked 2026-12-06)

| Option | What you get free | Runs this app? | Catch |
|---|---|---|---|
| **AWS Free plan** (accounts created on or after 2025-07-15) | USD 100 sign-up credit + up to USD 100 more from activities; **no charges on the Free plan** | yes: EC2 **t3.small** (x86) or **t4g.small** (ARM) + Docker Compose, this runbook | ends after **6 months or when credits run out**, whichever is first; then the account closes unless upgraded to the Paid plan (content kept 90 days) |
| **Oracle Cloud Always Free** | Ampere A1: **2 OCPU + 12 GB RAM total**, 200 GB block storage, no end date | yes: ARM VM, [section below](#free-alternative-oracle-cloud-always-free-arm) | idle instances (7 days under 20 % CPU, network and memory) may be reclaimed |

AWS for the course demo (Dec 10), Oracle A1 as the long-term free home. Accounts created before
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
