# Deploy commands log

Every command run for the AWS rehearsal, in order, with its result. Secrets are never written here.

## 2026-12-08/09: first rehearsal (account …5944, ca-central-1)

| # | Command | Result |
|---|---|---|
| 1 | `aws sts get-caller-identity` | IAM user `AWS_CLI_ALE`, account …5944 |
| 2 | Generate `infra/deploy/demo.env` from `.env.example` with a random `JWT_SECRET` and `POSTGRES_PASSWORD` (Python `secrets.token_urlsafe`), `chmod 600`; file is git-ignored | `LLM_API_KEY` empty, `LLM_PROVIDER=fake`, `EMBED_PROVIDER=fake` |
| 3 | `AWS_PROFILE=default ALLOW_DEFAULT_PROFILE=1 YES=1 infra/deploy/demo_day.sh test-cycle` | key pair, security group (SSH from one IP, 80/443 open), t3.small `i-0795c9e947ab8ac18`, Elastic IP created; **SSH did not answer within 3 min** (AWS held the first launch in the region for account validation; a "request validated" email arrived during the run) |
| 4 | (automatic, trap) `demo_day.sh destroy` | instance terminated, Elastic IP released, security group and key pair deleted; "verified: nothing tagged Project=autocv-calibrada is left" |
| 5 | `aws ec2 describe-instances / describe-addresses / describe-security-groups --filters Name=tag:Project,Values=autocv-calibrada --region ca-central-1` | only the terminated instance listed; no address, no group |
| 6 | `curl -4 https://checkip.amazonaws.com`; `bash -c 'echo > /dev/tcp/github.com/22'` | public IPv4 detected correctly; outbound port 22 open (network not the cause) |
| 7 | `rm ~/.ssh/calibrada-demo.pem` | local key of the deleted key pair removed |
| 8 | `aws bedrock list-foundation-models --region ca-central-1` and `us-east-1` | **AccessDenied**: the IAM user has no Bedrock permissions |

## 2026-12-09: rehearsals in the test account (800148507436, profile `factu-test`, ca-central-1)

| # | Command | Result |
|---|---|---|
| 9 | `aws sso login --sso-session source-sso`; `AWS_PROFILE=factu-test aws sts get-caller-identity` | role AdministratorAccess in the test account |
| 10 | `aws bedrock list-foundation-models` / `list-inference-profiles` (ca-central-1, us-east-1) | Ergo 1.0 (`global.`), Nova Micro (us-east-1), Nova Lite (`ca.`), Nova 2 Lite, Titan Embeddings V2 available |
| 11 | boto3 Converse test calls | Nova Micro "ok" 1.8 s; Nova Lite "ok" 0.7 s; Ergo answers (reasoning tokens need a larger max) |
| 12 | `AWS_PROFILE=factu-test YES=1 infra/deploy/demo_day.sh test-cycle` (Bedrock settings in demo.env) | **FAIL**: SSH "did not answer"; resources destroyed and verified |
| 13 | probe instance + `/dev/tcp/<ip>/22` check, then terminated and its security group deleted | port 22 reachable at once: AWS and the network were fine |
| 14 | diagnosis: `ssh-add -l` lists 12 keys; sshd stops after 6 failed keys | fix: `-o IdentitiesOnly=yes` in demo_day.sh (only the deploy key is offered) |
| 15 | `AWS_PROFILE=factu-test YES=1 infra/deploy/demo_day.sh test-cycle` | **PASS**: /health ok (PostgreSQL, fastembed, `bedrock` / `amazon.nova-micro-v1:0`), frontend ok, assistant answered through Bedrock via the instance role; IAM role, instance profile, instance, Elastic IP, security group and key pair deleted; nothing tagged left |
