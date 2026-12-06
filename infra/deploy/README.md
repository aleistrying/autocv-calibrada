# Deploy runbook: one EC2 instance (ca-central-1)

Result: `https://<public-ip>.sslip.io` serving the app with automatic HTTPS (Caddy + Let's
Encrypt), PostgreSQL + pgvector in a container, demo login on. About 30 minutes the first time.
Cost: a t3.small is roughly USD 0.02/hour plus ~USD 2/month for a 20 GB disk; stop it when idle.

## 1. Create the instance

1. AWS console, region **Canada (Central) ca-central-1** > EC2 > Launch instance.
2. AMI **Ubuntu Server 24.04 LTS** (x86_64), type **t3.small** or larger (2 GB RAM; use t3.medium
   with the Ollama profile), storage 20 GB gp3, create/download a key pair.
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

Add `https://<public-ip>.sslip.io` to the OAuth client's **Authorized JavaScript origins**
(docs/SETUP.md §4) and set `GOOGLE_CLIENT_ID` in `.env`, then `up -d` again. Without this the
button shows "origin_mismatch". Demo login keeps working regardless.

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

An Ampere A1 VM (up to 4 OCPU / 24 GB RAM, Ubuntu 24.04 **aarch64**) costs nothing and can even run
qwen3:1.7b on CPU. The same steps apply (open 80/443 in both the VCN security list and the
instance firewall: `sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT`). The images
must build for **linux/arm64**: the Dockerfiles only use multi-arch base images
(`python:3.12-slim`, `node:22-alpine`, `caddy:2-alpine`, `pgvector/pgvector:pg16`) and
dependencies with arm64 wheels, and the `docker-arm64` CI job checks it on every push to main.
Keep it that way when adding dependencies.
