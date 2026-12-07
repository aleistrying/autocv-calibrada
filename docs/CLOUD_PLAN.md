# Phase 3 cloud plan: AutoCV on AWS, ready to grow

**Status: a plan, nothing here is built.** Today the app runs as one Docker Compose stack on one VM
(`infra/deploy/`), which is right for a demo and a few testers. This page is the target for Phase 3 in
[PLAN.md](PLAN.md) ("Always on"): real users, daily ingest that never blocks the website, per-user schedules,
and limits on spend. Region: ca-central-1 (Canadian users and data).

## The picture

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| CF[CloudFront<br/>React build from S3]
  U -->|HTTPS /v1| ALB[Application Load Balancer]
  ALB --> API[ECS Fargate service: api<br/>2 tasks, autoscaling]
  API --> RDS[(RDS PostgreSQL 16<br/>+ pgvector)]
  API -->|enqueue| Q[SQS queues<br/>ingest, cv-extract, digest]
  EB[EventBridge Scheduler<br/>daily 08:00 + per-user times] --> Q
  Q --> W[ECS Fargate service: workers<br/>scale with queue depth, 0 when idle]
  W --> RDS
  W --> S3[(S3: raw postings,<br/>CV files, LLM cache)]
  W -->|HTTPS| LLM[LLM provider]
  W -->|HTTPS| Boards[Greenhouse / Lever boards]
  API --> S3
  SM[Secrets Manager] -.-> API
  SM -.-> W
  API -.logs, metrics.-> CW[CloudWatch]
  W -.logs, metrics.-> CW
  CW -->|alarms| SNS[SNS: email / Slack]
```

## What each piece does, and why

| Piece | Job | Why this and not something else |
|---|---|---|
| **CloudFront + S3** | serves the React build | static files cost almost nothing and load fast; the API containers only do API work |
| **ALB** | HTTPS (ACM certificate), health checks, spreads requests over API tasks | replaces Caddy; drains a task before a deploy removes it |
| **ECS Fargate, `api`** | today's `infra/Dockerfile.api` image, unchanged | no servers to patch; two tasks in two AZs so one failure or deploy is not an outage. An EC2 Auto Scaling group is the cheaper option at steady load, at the cost of patching the hosts |
| **SQS + ECS `workers`** | ingest runs, CV extraction, Slack/email digests, per-user re-scoring | LLM calls take seconds to minutes; in a queue they never hold a web request open. A failed message is retried, then lands in a dead-letter queue for a look |
| **EventBridge Scheduler** | the daily 08:00 ingest and each user's own digest time | replaces APScheduler inside the API, which would run once per task if there were two |
| **RDS PostgreSQL + pgvector** | the same schema and Alembic migrations as today | managed backups (7 days point-in-time), minor-version patching; Single-AZ at first, Multi-AZ when downtime matters |
| **S3** | raw board payloads (`var/raw/<day>/` today), uploaded CV files, the LLM response cache | the container disk is temporary; S3 is cheap, versioned, and a lifecycle rule deletes raw payloads after 90 days |
| **Secrets Manager** | `JWT_SECRET`, database password, LLM key, Slack webhook | injected into the tasks at start; rotated without a rebuild; nothing secret in images or task definitions |
| **CloudWatch** | logs (30-day retention), metrics, alarms | alarms on 5xx rate, API p95 latency, queue age, dead-letter count, RDS CPU and free storage; a dashboard per environment |

Rate limits (`LLM_RATE_LIMIT_*`) move from each process's memory to the database or ElastiCache Redis, so
every API task counts the same requests. AWS Budgets keeps the monthly alarm from the runbook.

## Network and security in one paragraph

One VPC, two AZs. The ALB sits in public subnets; API and worker tasks in private subnets with VPC endpoints for
S3, SQS, Secrets Manager, ECR and CloudWatch, so most traffic never needs a NAT gateway. Workers still reach the
job boards and the LLM provider over the internet, which needs one NAT gateway (the single biggest fixed cost
below) or, to save it early on, public subnets with security groups that allow no inbound traffic. RDS accepts
connections only from the API and worker security groups. Each service has its own IAM task role with only the
queues, bucket prefixes and secrets it uses.

## Rough monthly cost at small scale (ca-central-1, on-demand, USD)

Assumes up to a few hundred users, two small API tasks, workers running a couple of hours a day.

| Item | Size | Per month |
|---|---|---|
| ECS Fargate `api` | 2 tasks x 0.5 vCPU / 1 GB, always on | ~40 |
| ECS Fargate `workers` | 0.5 vCPU / 1 GB, ~3 h/day | ~3 |
| Application Load Balancer | 1 ALB, low traffic | ~22 |
| RDS PostgreSQL | db.t4g.micro, 20 GB gp3, Single-AZ, 7-day backups | ~16 |
| NAT gateway | 1, little data | ~37 |
| S3 + CloudFront | a few GB, low traffic | ~2 |
| SQS, EventBridge Scheduler | well under the free request tiers | ~0 |
| Secrets Manager | 5 secrets | ~2 |
| CloudWatch | logs, 10 alarms, 1 dashboard | ~8 |
| ECR, public IPv4, Route 53 | images, ALB addresses, one hosted zone | ~6 |
| **Total AWS** | | **~135** |

Without the NAT gateway (public subnets, inbound blocked) it is about **USD 100**. The LLM bill comes on top
and depends on the model and the limits; the per-user and global limits are what keep it predictable. For
comparison, today's single t3.small is about USD 22 a month if left running.

## Path from today, smallest steps first

1. Images to **ECR** from CI (they already build for amd64 and arm64).
2. Database to **RDS**, raw payloads and CV files to **S3** behind a small storage interface (today it is a
   local folder: `FILE_STORE_DIR`, `var/raw/`).
3. `api` to **ECS Fargate behind the ALB**, the frontend to **S3 + CloudFront**; secrets to Secrets Manager.
4. Ingest and CV extraction to **SQS + workers**; the scheduler moves to EventBridge; per-user schedules.
5. Rate limits to a shared store; CloudWatch alarms and a cost dashboard; Multi-AZ when there are users to
   protect.

Infrastructure as code (Terraform or AWS CDK) from step 1, so the whole stack can be created and destroyed
with one command, the same promise `infra/deploy/demo_day.sh` makes for the demo VM.
