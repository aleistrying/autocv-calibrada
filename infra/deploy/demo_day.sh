#!/usr/bin/env bash
# Demo day on one EC2 instance: launch it, check it, stop it, delete it. Uses the AWS CLI only.
#
#   infra/deploy/demo_day.sh plan      read-only checks + AWS --dry-run of every create call (launches nothing)
#   infra/deploy/demo_day.sh reserve-ip  allocate (or find) the tagged Elastic IP and print its sslip.io URL, without an
#                                      instance; idempotent. `up` then lands on that URL (about USD 0.005/h while idle)
#   infra/deploy/demo_day.sh up        launch (or start) the instance, ship the code and .env, run compose
#   infra/deploy/demo_day.sh status    state, URL and an estimated cost so far
#   infra/deploy/demo_day.sh down      stop the instance (no compute charge; disk still billed) and KEEP the Elastic IP,
#                                      disassociated, so the URL survives; RELEASE_EIP=1 releases it as well
#   infra/deploy/demo_day.sh destroy   terminate, release the Elastic IP, delete the security group and key pair,
#                                      then verify that nothing tagged Project=autocv-calibrada is left
#   infra/deploy/demo_day.sh smoke     curl /health, the frontend and the deck (/slides/deck.html) on the public URL; with
#                                      Bedrock in the env file it also asks the assistant one question; non-zero on failure
#   infra/deploy/demo_day.sh test-cycle  rehearsal: up -> wait for /health -> smoke -> destroy (destroy ALWAYS runs)
#   infra/deploy/demo_day.sh ship-db DUMP  copy a database dump (scripts/db_snapshot.py build) to the running instance,
#                                      pg_restore --clean it into the compose Postgres in one transaction, restart the api
#
# The AWS profile must be explicit: AWS_PROFILE=personal infra/deploy/demo_day.sh <command>
# (or --profile personal as the first arguments). The default profile is refused unless ALLOW_DEFAULT_PROFILE=1,
# so a company account can never be used by accident. Commands that create things print the account id and
# ask you to type 'yes' first (YES=1 skips the prompt).
#
# Settings (environment variables, all optional):
#   AWS_PROFILE      REQUIRED: which AWS CLI profile to use (or --profile NAME)
#   ALLOW_DEFAULT_PROFILE  1 = permit running without a named profile (not recommended)
#   REGION           ca-central-1          INSTANCE_TYPE   t3.small         DISK_GB   20
#   NAME             calibrada-demo (Name tag, security group, key pair)
#   USE_EIP          1 = allocate an Elastic IP so the sslip.io URL and Google origin survive stop/start
#   ENV_FILE         infra/deploy/demo.env (git-ignored): the server's .env; SITE_ADDRESS and CORS_ORIGINS
#                    are filled in by this script
#   GIT_REF          HEAD: the commit that is shipped (git archive, so uncommitted changes are not sent)
#   KEY_FILE         ~/.ssh/<NAME>.pem (created with the key pair when missing)
#   YES              1 = skip the confirmation prompts (create and destroy)
#   SMOKE_URL        smoke: base URL to test instead of the instance's sslip.io URL
#   RELEASE_EIP      down: 1 = also release the tagged Elastic IP (default: keep it, so the URL stays the same)
#   DB_SNAPSHOT      up: a dump to ship-db as soon as compose is up (the catalog and every embedding, pre-computed)
#
# Why the code and .env go over SSH and not in user-data: the repository is private (the server has no
# GitHub credentials) and user-data is readable by anyone with EC2 console access and from inside the
# instance's metadata service, so secrets never go there. User-data only installs swap and Docker.
# Amazon Bedrock (LLM_PROVIDER=bedrock and/or EMBED_PROVIDER=bedrock_titan in the env file): `up` creates an IAM role +
# instance profile "$NAME-bedrock" (tag Project=autocv-calibrada) that allows only bedrock:InvokeModel,
# InvokeModelWithResponseStream and Converse* on the configured model / inference-profile ids, and attaches it to
# the instance. The server never gets AWS keys: boto3 in the container uses the instance role (IMDSv2, hop limit 2
# so a container can reach it). `destroy` detaches and deletes the profile and role and verifies they are gone.
# Full checklists (before and after): infra/deploy/README.md, section "Demo day".
set -euo pipefail

# --profile NAME may come first (before the subcommand); it is exported as AWS_PROFILE for every aws call.
if [ "${1:-}" = "--profile" ]; then
  [ -n "${2:-}" ] || { echo "error: --profile needs a name" >&2; exit 2; }
  export AWS_PROFILE="$2"; shift 2
elif [[ "${1:-}" == --profile=* ]]; then
  export AWS_PROFILE="${1#--profile=}"; shift
fi

REGION="${REGION:-ca-central-1}"
INSTANCE_TYPE="${INSTANCE_TYPE:-t3.small}"
DISK_GB="${DISK_GB:-20}"
NAME="${NAME:-calibrada-demo}"
USE_EIP="${USE_EIP:-1}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="${ENV_FILE:-$REPO_ROOT/infra/deploy/demo.env}"
GIT_REF="${GIT_REF:-HEAD}"
KEY_NAME="${KEY_NAME:-$NAME}"
KEY_FILE="${KEY_FILE:-$HOME/.ssh/$KEY_NAME.pem}"
KNOWN_HOSTS="$HOME/.ssh/${NAME}_known_hosts"
PROJECT_TAG="autocv-calibrada"
UBUNTU_OWNER="099720109477"   # Canonical's AWS account (official Ubuntu AMIs)

# On-demand prices in ca-central-1, USD (checked 2026-12-06; override if they change).
PRICE_INSTANCE_HOUR="${PRICE_INSTANCE_HOUR:-0.0232}"   # t3.small, Linux
PRICE_IPV4_HOUR="${PRICE_IPV4_HOUR:-0.005}"            # every public IPv4, attached or not
PRICE_GP3_GB_MONTH="${PRICE_GP3_GB_MONTH:-0.088}"      # gp3 storage

TAGS="{Key=Name,Value=$NAME},{Key=Project,Value=$PROJECT_TAG},{Key=Purpose,Value=demo-day},{Key=ManagedBy,Value=demo_day.sh}"

say() { printf '\033[1m==> %s\033[0m\n' "$*" >&2; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
ec2() { aws --region "$REGION" ec2 "$@"; }
none_to_empty() { [ "$1" = "None" ] && echo "" || echo "$1"; }

# Refuse the default profile (and raw env credentials) unless ALLOW_DEFAULT_PROFILE=1.
require_explicit_profile() {
  [ "${ALLOW_DEFAULT_PROFILE:-0}" = 1 ] && { warn "ALLOW_DEFAULT_PROFILE=1: using whatever the default credentials are"; return; }
  if [ -z "${AWS_PROFILE:-}" ] || [ "$AWS_PROFILE" = default ]; then
    die "no explicit AWS profile. Run: AWS_PROFILE=personal $0 <command>   (or --profile personal)"
  fi
  local profiles; profiles=$(aws configure list-profiles 2>/dev/null || true)
  grep -qx -- "$AWS_PROFILE" <<<"$profiles" \
    || die "profile '$AWS_PROFILE' is not configured (aws configure --profile $AWS_PROFILE, or aws sso login --profile $AWS_PROFILE)"
}

account_id() { aws sts get-caller-identity --query Account --output text; }

# Show where this will run and make the human confirm it before anything is created.
confirm_account() {
  local what="$1" answer
  say "AWS account ${ACCOUNT_ID}  profile=${AWS_PROFILE:-<default>}  region=$REGION"
  echo "  caller: $(aws sts get-caller-identity --query Arn --output text)" >&2
  echo "  about to: $what" >&2
  [ "${YES:-0}" = 1 ] && return 0
  read -r -p "Is this the account that should pay? Type 'yes' to continue: " answer
  [ "$answer" = yes ] || die "not confirmed; nothing created"
}

need_tools() {
  command -v aws >/dev/null || die "the AWS CLI is not installed (https://docs.aws.amazon.com/cli/)"
  require_explicit_profile
  command -v python3 >/dev/null || die "python3 is needed for the cost estimate"
  aws sts get-caller-identity --query Arn --output text >/dev/null 2>&1 \
    || die "AWS credentials are missing or expired (aws configure / aws sso login)"
  ACCOUNT_ID=$(account_id)
}
ACCOUNT_ID=""

# ---------------------------------------------------------------- lookups (read-only)

my_ip() { curl -fsS --max-time 5 https://checkip.amazonaws.com | tr -d '[:space:]'; }

default_vpc() {
  none_to_empty "$(ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)"
}

ubuntu_ami() {
  # The SSM public parameter is the canonical pointer; fall back to the newest image by name.
  local ami
  ami=$(aws --region "$REGION" ssm get-parameter --query Parameter.Value --output text \
        --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id 2>/dev/null || true)
  if [ -z "$ami" ]; then
    ami=$(ec2 describe-images --owners "$UBUNTU_OWNER" --output text \
          --filters "Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*" \
                    Name=state,Values=available \
          --query 'sort_by(Images,&CreationDate)[-1].ImageId')
  fi
  none_to_empty "$ami"
}

instance_id() {
  none_to_empty "$(ec2 describe-instances --output text \
    --filters "Name=tag:Name,Values=$NAME" "Name=tag:Project,Values=$PROJECT_TAG" \
              Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'Reservations[0].Instances[0].InstanceId')"
}

instance_field() { none_to_empty "$(ec2 describe-instances --instance-ids "$1" --query "Reservations[0].Instances[0].$2" --output text)"; }

sg_id() {
  none_to_empty "$(ec2 describe-security-groups --output text \
    --filters "Name=group-name,Values=$NAME" "Name=vpc-id,Values=$1" --query 'SecurityGroups[0].GroupId')"
}

eip_alloc() {
  none_to_empty "$(ec2 describe-addresses --output text \
    --filters "Name=tag:Name,Values=$NAME" "Name=tag:Project,Values=$PROJECT_TAG" --query 'Addresses[0].AllocationId')"
}

sslip_host() { echo "${1//./-}.sslip.io"; }

eip_public_ip() { none_to_empty "$(ec2 describe-addresses --allocation-ids "$1" --query 'Addresses[0].PublicIp' --output text)"; }
eip_association() { none_to_empty "$(ec2 describe-addresses --allocation-ids "$1" --query 'Addresses[0].AssociationId' --output text)"; }

# ---------------------------------------------------------------- .env checks (values are never printed)

env_get() { grep -m1 "^$1=" "$ENV_FILE" 2>/dev/null | cut -d'=' -f2- | sed 's/[[:space:]]*#.*$//' || true; }

# ---------------------------------------------------------------- Amazon Bedrock: role instead of keys
BEDROCK_ROLE="${BEDROCK_ROLE:-$NAME-bedrock}"   # role and instance profile share this name

llm_bedrock_wanted() {   # the app's own LLM / judge / embeddings on Bedrock
  [ "$(env_get LLM_PROVIDER)" = bedrock ] || [ "$(env_get JUDGE_PROVIDER)" = bedrock ] \
    || [ "$(env_get EMBED_PROVIDER)" = bedrock_titan ]
}
bedrock_wanted() { redact_wanted || llm_bedrock_wanted; }   # + the redaction second pass (on unless set to off)

iam() { aws iam "$@"; }   # IAM is global: no --region

# Model ARNs the role may invoke, one per line. A geo/global inference-profile id (global.amazon.ergo-1.0) needs the
# profile ARN in the instance's region AND the underlying foundation model in any region it routes to.
bedrock_resource_arns() {
  local llm judge region embed_region id base rregion
  llm=$(env_get LLM_MODEL); judge=$(env_get JUDGE_MODEL)
  region=$(env_get BEDROCK_REGION); region="${region:-ca-central-1}"
  embed_region=$(env_get BEDROCK_EMBED_REGION); embed_region="${embed_region:-ca-central-1}"
  for id in $( { [ "$(env_get LLM_PROVIDER)" = bedrock ] && echo "$llm"; [ "$(env_get JUDGE_PROVIDER)" = bedrock ] && echo "${judge:-$llm}"; redact_wanted && echo "R:$(redact_model)"; } | sort -u); do
    [ -n "$id" ] || continue
    rregion="$region"
    case "$id" in R:*) id="${id#R:}"; rregion=$(redact_region) ;; esac
    base="${id#global.}"; base="${base#us.}"; base="${base#ca.}"; base="${base#eu.}"; base="${base#apac.}"
    echo "arn:aws:bedrock:*::foundation-model/$base"
    if [ "$base" != "$id" ]; then
      echo "arn:aws:bedrock:$rregion:$ACCOUNT_ID:inference-profile/$id"
      echo "arn:aws:bedrock:::foundation-model/$base"   # global profiles name the model without a region
    fi
  done
  if [ "$(env_get EMBED_PROVIDER)" = bedrock_titan ]; then
    id=$(env_get BEDROCK_EMBED_MODEL); echo "arn:aws:bedrock:$embed_region::foundation-model/${id:-amazon.titan-embed-text-v2:0}"
  fi | sort -u
}

bedrock_policy_json() {
  local arns; arns=$(bedrock_resource_arns | sort -u)
  [ -n "$arns" ] || die "Bedrock is selected in $ENV_FILE but no model id is set (LLM_MODEL)"
  # shellcheck disable=SC2086  # one argument per ARN
  python3 - $arns <<'PY'
import json, sys
arns = sys.argv[1:]
print(json.dumps({"Version": "2012-10-17", "Statement": [{
    "Sid": "InvokeOnlyTheDemoModels", "Effect": "Allow",
    "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:Converse*"],
    "Resource": arns}]}))
PY
}

bedrock_role_exists() { iam get-role --role-name "$BEDROCK_ROLE" >/dev/null 2>&1; }
bedrock_profile_exists() { iam get-instance-profile --instance-profile-name "$BEDROCK_ROLE" >/dev/null 2>&1; }

# Create (or refresh the policy of) the role + instance profile. Idempotent.
ensure_bedrock_role() {
  local trust policy
  trust='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
  policy=$(bedrock_policy_json)
  if ! bedrock_role_exists; then
    say "creating IAM role $BEDROCK_ROLE (Bedrock invoke only, tag Project=$PROJECT_TAG)"
    iam create-role --role-name "$BEDROCK_ROLE" --assume-role-policy-document "$trust" \
      --description "AutoCV demo day: invoke the demo Bedrock models only" \
      --tags "Key=Name,Value=$NAME" "Key=Project,Value=$PROJECT_TAG" "Key=Purpose,Value=demo-day" "Key=ManagedBy,Value=demo_day.sh" >/dev/null
  fi
  iam put-role-policy --role-name "$BEDROCK_ROLE" --policy-name bedrock-invoke --policy-document "$policy"
  if ! bedrock_profile_exists; then
    say "creating instance profile $BEDROCK_ROLE"
    iam create-instance-profile --instance-profile-name "$BEDROCK_ROLE" \
      --tags "Key=Name,Value=$NAME" "Key=Project,Value=$PROJECT_TAG" "Key=Purpose,Value=demo-day" "Key=ManagedBy,Value=demo_day.sh" >/dev/null
    iam add-role-to-instance-profile --instance-profile-name "$BEDROCK_ROLE" --role-name "$BEDROCK_ROLE"
    sleep 10   # IAM is eventually consistent: a new profile is not always attachable at once
  fi
}

# Attach the profile to instance $1 (retrying while IAM propagates) and let containers reach IMDSv2 (hop limit 2).
attach_bedrock_role() {
  local id="$1" assoc _
  assoc=$(none_to_empty "$(ec2 describe-iam-instance-profile-associations --filters "Name=instance-id,Values=$id" \
            Name=state,Values=associated,associating --query 'IamInstanceProfileAssociations[0].AssociationId' --output text)")
  if [ -z "$assoc" ]; then
    say "attaching instance profile $BEDROCK_ROLE to $id"
    for _ in $(seq 1 12); do
      ec2 associate-iam-instance-profile --instance-id "$id" --iam-instance-profile "Name=$BEDROCK_ROLE" >/dev/null 2>&1 && break
      sleep 5
    done
    [ -n "$(none_to_empty "$(ec2 describe-iam-instance-profile-associations --filters "Name=instance-id,Values=$id" \
          Name=state,Values=associated,associating --query 'IamInstanceProfileAssociations[0].AssociationId' --output text)")" ] \
      || die "could not attach instance profile $BEDROCK_ROLE to $id"
  fi
  ec2 modify-instance-metadata-options --instance-id "$id" --http-tokens required --http-endpoint enabled \
    --http-put-response-hop-limit 2 >/dev/null
}

# Detach from every instance, then delete profile, inline policy and role. Prints what is still there (none = OK).
# Only things tagged Project=$PROJECT_TAG are touched.
destroy_bedrock_role() {
  local tag a
  if bedrock_role_exists; then
    tag=$(iam list-role-tags --role-name "$BEDROCK_ROLE" --query "Tags[?Key=='Project'].Value | [0]" --output text 2>/dev/null || true)
    if [ "$tag" != "$PROJECT_TAG" ]; then
      warn "IAM role $BEDROCK_ROLE exists but is not tagged Project=$PROJECT_TAG: not touching it"
      return 0
    fi
  elif ! bedrock_profile_exists; then
    return 0
  fi
  for a in $(ec2 describe-iam-instance-profile-associations --query \
        "IamInstanceProfileAssociations[?contains(IamInstanceProfile.Arn,'instance-profile/$BEDROCK_ROLE')].AssociationId" --output text); do
    say "detaching instance profile ($a)"
    ec2 disassociate-iam-instance-profile --association-id "$a" >/dev/null 2>&1 || true
  done
  if bedrock_profile_exists; then
    say "deleting instance profile $BEDROCK_ROLE"
    iam remove-role-from-instance-profile --instance-profile-name "$BEDROCK_ROLE" --role-name "$BEDROCK_ROLE" 2>/dev/null || true
    iam delete-instance-profile --instance-profile-name "$BEDROCK_ROLE"
  fi
  if bedrock_role_exists; then
    say "deleting IAM role $BEDROCK_ROLE"
    for a in $(iam list-role-policies --role-name "$BEDROCK_ROLE" --query PolicyNames --output text); do
      iam delete-role-policy --role-name "$BEDROCK_ROLE" --policy-name "$a"
    done
    iam delete-role --role-name "$BEDROCK_ROLE"
  fi
}

check_env_file() {
  [ -f "$ENV_FILE" ] || die "missing $ENV_FILE. Create it: cp .env.example $ENV_FILE, then fill it in (README: Demo day)"
  local jwt pg
  jwt=$(env_get JWT_SECRET); pg=$(env_get POSTGRES_PASSWORD)
  [ "${#jwt}" -ge 32 ] && [ "$jwt" != "change-me-to-a-long-random-string-32-chars-min" ] \
    || die "JWT_SECRET in $ENV_FILE must be random and >= 32 characters (openssl rand -hex 32)"
  [ -n "$pg" ] && [ "$pg" != "calibrada" ] || die "POSTGRES_PASSWORD in $ENV_FILE must be changed (openssl rand -hex 16)"
  [ "$(env_get DEV_MODE)" = "true" ] && warn "DEV_MODE=true in $ENV_FILE is ignored: the server always gets DEV_MODE=false"
  [ -n "$(env_get ADMIN_EMAILS)" ] || warn "ADMIN_EMAILS is empty: with DEV_MODE=false nobody can open the Lab or start an ingest run"
  [ -n "$(env_get GOOGLE_CLIENT_ID)" ] || warn "GOOGLE_CLIENT_ID is empty: only demo login will show"
  if grep -q -E '^(AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN)=.' "$ENV_FILE"; then
    die "AWS keys in $ENV_FILE: never ship keys to the server. Bedrock uses the instance role (remove them)"
  fi
  if llm_bedrock_wanted; then
    [ -n "$(env_get LLM_MODEL)" ] || [ "$(env_get EMBED_PROVIDER)" = bedrock_titan ] \
      || die "LLM_PROVIDER=bedrock needs LLM_MODEL in $ENV_FILE (a model or inference-profile id)"
    [ "$(env_get LLM_PROVIDER)" != bedrock ] || [ -n "$(env_get BEDROCK_REGION)" ] \
      || warn "BEDROCK_REGION is empty: the default ca-central-1 is used (Nova Micro is only in us-east-1)"
  fi
  case "$(env_get LLM_PROVIDER)" in
    ""|fake) warn "LLM_PROVIDER is fake: answers are deterministic placeholders" ;;
    openai_compat) [ -n "$(env_get LLM_API_KEY)" ] || warn "LLM_PROVIDER=openai_compat but LLM_API_KEY is empty" ;;
  esac
}

# Copy of ENV_FILE with the host-dependent lines set for this IP. DEV_MODE is always false on a public
# server: users never get the Lab or the scoring internals (ADMIN_EMAILS still open the Lab).
# The redaction second pass on the server: Bedrock in the account's own region (Nova Lite via the ca. profile by
# default), no local model, so a t3.small is enough. REDACT_SECOND_PASS=off in $ENV_FILE turns it off.
redact_env() {
  if [ "$(env_get REDACT_SECOND_PASS)" = off ]; then echo "REDACT_SECOND_PASS=off"; return; fi
  printf 'REDACT_SECOND_PASS=llm\nREDACT_LLM_PROVIDER=bedrock\nREDACT_LLM_MODEL=%s\nREDACT_BEDROCK_REGION=%s\n' \
    "$(redact_model)" "$(redact_region)"
}
redact_model() { local m; m=$(env_get REDACT_LLM_MODEL); echo "${m:-ca.amazon.nova-lite-v1:0}"; }
redact_region() { local r; r=$(env_get REDACT_BEDROCK_REGION); echo "${r:-ca-central-1}"; }
redact_wanted() { [ "$(env_get REDACT_SECOND_PASS)" != off ]; }

render_env() {
  local host="$1" out="$2"
  grep -v -E '^(SITE_ADDRESS|CORS_ORIGINS|DATABASE_URL|DEV_MODE|REDACT_SECOND_PASS|REDACT_LLM_PROVIDER|REDACT_LLM_MODEL|REDACT_BEDROCK_REGION|REDACT_LLM_BASE_URL)=' "$ENV_FILE" > "$out"
  printf 'SITE_ADDRESS=%s\nCORS_ORIGINS=https://%s\nDEV_MODE=false\n' "$host" "$host" >> "$out"
  redact_env >> "$out"
}

# ---------------------------------------------------------------- user-data: swap + Docker, nothing secret

user_data_file() {
  local f; f=$(mktemp)
  cat > "$f" <<'USERDATA'
#!/bin/bash
set -eux
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
curl -fsSL https://get.docker.com | sh
usermod -aG docker ubuntu
systemctl enable --now docker
touch /var/lib/calibrada-docker-ready
USERDATA
  echo "$f"
}

# ---------------------------------------------------------------- SSH helpers

ssh_opts=(-i "$KEY_FILE" -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$KNOWN_HOSTS"
          -o ConnectTimeout=8 -o ServerAliveInterval=20 -o BatchMode=yes -o IdentitiesOnly=yes)
# shellcheck disable=SC2029  # the remote commands are fixed strings, expanded on purpose
remote() { local ip="$1"; shift; ssh "${ssh_opts[@]}" "ubuntu@$ip" "$@"; }

wait_ssh() {
  local ip="$1"
  for _ in $(seq 1 40); do
    remote "$ip" true 2>/dev/null && return 0
    sleep 5
  done
  die "SSH to $ip did not answer in ~3 minutes (security group allows only your current IP)"
}

# ---------------------------------------------------------------- create / ensure

ensure_key_pair() {
  if ec2 describe-key-pairs --key-names "$KEY_NAME" >/dev/null 2>&1; then
    [ -f "$KEY_FILE" ] || die "key pair $KEY_NAME exists in AWS but $KEY_FILE is missing (set KEY_FILE)"
    return
  fi
  say "creating key pair $KEY_NAME -> $KEY_FILE"
  mkdir -p "$(dirname "$KEY_FILE")"
  ( umask 077; ec2 create-key-pair --key-name "$KEY_NAME" --key-type ed25519 \
      --tag-specifications "ResourceType=key-pair,Tags=[$TAGS]" --query KeyMaterial --output text > "$KEY_FILE" )
}

# Security group: SSH only from the current IP (the old SSH rule is replaced), 80/443 from anywhere.
ensure_security_group() {
  local vpc="$1" ip="$2" sg
  sg=$(sg_id "$vpc")
  if [ -z "$sg" ]; then
    say "creating security group $NAME"
    sg=$(ec2 create-security-group --group-name "$NAME" --vpc-id "$vpc" \
           --description "AutoCV demo day: SSH from owner IP, HTTP/HTTPS public" \
           --tag-specifications "ResourceType=security-group,Tags=[$TAGS]" --query GroupId --output text)
    ec2 authorize-security-group-ingress --group-id "$sg" --ip-permissions \
      'IpProtocol=tcp,FromPort=80,ToPort=80,IpRanges=[{CidrIp=0.0.0.0/0}],Ipv6Ranges=[{CidrIpv6=::/0}]' \
      'IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=0.0.0.0/0}],Ipv6Ranges=[{CidrIpv6=::/0}]' >/dev/null
  fi
  local old
  # shellcheck disable=SC2016  # backticks are JMESPath literals, not shell
  old=$(ec2 describe-security-groups --group-ids "$sg" --output text \
        --query 'SecurityGroups[0].IpPermissions[?FromPort==`22`].IpRanges[].CidrIp')
  for cidr in $old; do
    [ "$cidr" = "$ip/32" ] && continue
    ec2 revoke-security-group-ingress --group-id "$sg" --protocol tcp --port 22 --cidr "$cidr" >/dev/null
  done
  if ! grep -qw "$ip/32" <<<"$old"; then
    ec2 authorize-security-group-ingress --group-id "$sg" --protocol tcp --port 22 --cidr "$ip/32" >/dev/null
  fi
  echo "$sg"
}

launch_instance() {
  local sg="$1" ami ud id
  ami=$(ubuntu_ami); [ -n "$ami" ] || die "no Ubuntu 24.04 AMI found in $REGION"
  ud=$(user_data_file)
  say "launching $INSTANCE_TYPE from $ami in $REGION"
  # CpuCredits=standard: a t3 never bills "unlimited" burst surcharges. HttpTokens=required: IMDSv2 only.
  id=$(ec2 run-instances --image-id "$ami" --instance-type "$INSTANCE_TYPE" --key-name "$KEY_NAME" \
        --security-group-ids "$sg" --user-data "file://$ud" --count 1 \
        --credit-specification CpuCredits=standard \
        --metadata-options HttpTokens=required,HttpEndpoint=enabled \
        --block-device-mappings "DeviceName=/dev/sda1,Ebs={VolumeSize=$DISK_GB,VolumeType=gp3,DeleteOnTermination=true}" \
        --tag-specifications "ResourceType=instance,Tags=[$TAGS]" "ResourceType=volume,Tags=[$TAGS]" \
        --query 'Instances[0].InstanceId' --output text)
  rm -f "$ud"
  echo "$id"
}

# The tagged Elastic IP's allocation id, allocating it first if there is none (idempotent; found by Name + Project tag).
allocate_eip() {
  local alloc
  alloc=$(eip_alloc)
  if [ -z "$alloc" ]; then
    say "allocating an Elastic IP"
    alloc=$(ec2 allocate-address --domain vpc \
              --tag-specifications "ResourceType=elastic-ip,Tags=[$TAGS]" --query AllocationId --output text)
  fi
  echo "$alloc"
}

ensure_eip() {
  local id="$1" alloc
  alloc=$(allocate_eip)
  ec2 associate-address --instance-id "$id" --allocation-id "$alloc" --allow-reassociation >/dev/null
}

# ---------------------------------------------------------------- health, smoke, leftovers

wait_health() {   # wait_health BASE_URL [tries of 5 s]
  local base="$1" tries="${2:-30}" _
  for _ in $(seq 1 "$tries"); do
    curl -fsS --max-time 5 "$base/health" >/dev/null 2>&1 && return 0
    sleep 5
  done
  return 1
}

# Active postings and cached embeddings per (model, dim), read from the compose db over SSH. Counts only.
db_counts() {   # db_counts IP
  remote "$1" bash -s <<'REMOTE'
cd ~/autocv
sudo docker compose -f infra/docker-compose.yml --env-file .env exec -T db \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -F " " -v ON_ERROR_STOP=0' <<'SQL' 2>/dev/null
SELECT 'postings_active', count(*) FROM postings WHERE status = 'active';
SELECT 'embedding_cache', embed_model || ':' || embed_dim, count(*) FROM embedding_cache GROUP BY embed_model, embed_dim;
SQL
REMOTE
}

# Copy DUMP to the instance and restore it into the compose Postgres. The api is stopped meanwhile (no open
# connections during DROP), and the restore is one transaction (--single-transaction --exit-on-error): on any error
# the old database is left as it was. --clean --if-exists makes it repeatable. On start the api migrates (a no-op
# when the dump is at head) and seeds only what is missing, so the restored catalog and vectors are kept.
ship_db() {   # ship_db IP DUMP
  local pub="$1" dump="$2" rc=0
  [ -s "$dump" ] || die "database dump not found or empty: $dump (build one with scripts/db_snapshot.py build)"
  remote "$pub" 'cd ~/autocv && sudo docker compose -f infra/docker-compose.yml --env-file .env ps -q api | grep -q .' \
    || die "the app is not deployed on $pub yet: run '$0 up' first (or up with DB_SNAPSHOT=$dump)"
  say "copying $(du -h "$dump" | cut -f1) database dump to the instance"
  remote "$pub" 'umask 077; cat > ~/autocv/db_snapshot.dump.part && mv ~/autocv/db_snapshot.dump.part ~/autocv/db_snapshot.dump' < "$dump"
  say "restoring it into the compose Postgres (one transaction), api stopped meanwhile"
  # The script below reaches the server on stdin, so every command in it that could read stdin (docker compose
  # exec/stop/start) gets </dev/null; otherwise the first one swallows the rest of the script and nothing is restored.
  local out; out=$(remote "$pub" bash -s <<'REMOTE'
set -u
cd ~/autocv
dc() { sudo docker compose -f infra/docker-compose.yml --env-file .env "$@"; }
for _ in $(seq 1 30); do
  dc exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' </dev/null >/dev/null 2>&1 && break; sleep 2
done
dc stop api </dev/null >/dev/null 2>&1
rc=0
dc exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl \
  --single-transaction --exit-on-error' < db_snapshot.dump || rc=$?
dc start api </dev/null >/dev/null 2>&1
echo "restore-finished rc=$rc"
exit "$rc"
REMOTE
) || rc=$?
  # If the marker is missing, the script stopped early (e.g. stdin was swallowed): never report that as restored.
  grep -q '^restore-finished' <<<"$out" || die "the restore script did not run to the end on $pub (nothing restored)"
  [ "$rc" = 0 ] || die "pg_restore failed (exit $rc): the database was left as it was; the api was restarted"
  local host; host=$(sslip_host "$pub")
  wait_health "https://$host" 40 || warn "https://$host/health not answering yet after the restore"
  db_counts "$pub" | sed 's/^/  db  /'
}

cmd_ship_db() {
  need_tools
  local dump="${1:-${DB_SNAPSHOT:-}}" id pub
  [ -n "$dump" ] || die "usage: $0 ship-db PATH_TO_DUMP"
  id=$(instance_id); [ -n "$id" ] || die "no instance named $NAME: run '$0 up' first"
  pub=$(instance_field "$id" PublicIpAddress); [ -n "$pub" ] || die "instance $id has no public IP (stopped?)"
  ship_db "$pub" "$dump"
}

public_url() {
  if [ -n "${SMOKE_URL:-}" ]; then echo "${SMOKE_URL%/}"; return; fi
  local id pub
  id=$(instance_id); [ -n "$id" ] || return 1
  pub=$(instance_field "$id" PublicIpAddress); [ -n "$pub" ] || return 1
  echo "https://$(sslip_host "$pub")"
}

# Everything still carrying Project=autocv-calibrada (terminated instances do not count). Prints one line per leftover.
leftovers() {
  local f="Name=tag:Project,Values=$PROJECT_TAG"
  ec2 describe-instances --filters "$f" Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down \
    --query 'Reservations[].Instances[].InstanceId' --output text | tr '\t' '\n' | sed '/^$/d;s/^/instance /'
  ec2 describe-volumes --filters "$f" --query 'Volumes[].VolumeId' --output text | tr '\t' '\n' | sed '/^$/d;s/^/volume /'
  ec2 describe-addresses --filters "$f" --query 'Addresses[].AllocationId' --output text | tr '\t' '\n' | sed '/^$/d;s/^/elastic-ip /'
  ec2 describe-security-groups --filters "$f" --query 'SecurityGroups[].GroupId' --output text | tr '\t' '\n' | sed '/^$/d;s/^/security-group /'
  ec2 describe-key-pairs --filters "$f" --query 'KeyPairs[].KeyName' --output text | tr '\t' '\n' | sed '/^$/d;s/^/key-pair /'
  if iam get-role --role-name "$BEDROCK_ROLE" >/dev/null 2>&1; then echo "iam-role $BEDROCK_ROLE"; fi
  if iam get-instance-profile --instance-profile-name "$BEDROCK_ROLE" >/dev/null 2>&1; then echo "iam-instance-profile $BEDROCK_ROLE"; fi
  ec2 describe-snapshots --owner-ids self --filters "$f" --query 'Snapshots[].SnapshotId' --output text | tr '\t' '\n' | sed '/^$/d;s/^/snapshot /'
}

# ---------------------------------------------------------------- commands

cmd_plan() {
  need_tools
  say "read-only checks"
  echo "identity:  $(aws sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/<account>/')"
  local vpc ami ip
  vpc=$(default_vpc); ami=$(ubuntu_ami)
  ip=$(my_ip || true)
  echo "region:    $REGION   type: $INSTANCE_TYPE   disk: ${DISK_GB} GB gp3   EIP: $([ "$USE_EIP" = 1 ] && echo yes || echo no)"
  echo "VPC:       ${vpc:-MISSING (no default VPC in $REGION)}"
  echo "AMI:       ${ami:-MISSING}"
  echo "your IP:   $([ -n "$ip" ] && echo "found (SSH will be limited to it)" || echo "NOT found")"
  echo "existing:  instance=$(instance_id || true) sg=$( [ -n "$vpc" ] && sg_id "$vpc" || true) eip=$(eip_alloc || true)"
  if [ -f "$ENV_FILE" ]; then (check_env_file && echo "env file:  OK") || true; else echo "env file:  missing ($ENV_FILE)"; fi

  say "AWS --dry-run of each create call (DryRunOperation = allowed; nothing is created)"
  dry() {
    local label="$1"; shift
    local out
    out=$("$@" --dry-run 2>&1 || true)
    if grep -q DryRunOperation <<<"$out"; then echo "  ok        $label"
    else echo "  BLOCKED   $label: $(grep -oE '\((\w+)\)' <<<"$out" | head -1) $(tail -1 <<<"$out" | cut -c1-140)"; fi
  }
  dry "create-key-pair" ec2 create-key-pair --key-name "$KEY_NAME-dryrun" --key-type ed25519
  dry "create-security-group" ec2 create-security-group --group-name "$NAME-dryrun" --vpc-id "${vpc:-vpc-none}" \
      --description dryrun
  local ud; ud=$(user_data_file)
  dry "run-instances ($INSTANCE_TYPE)" ec2 run-instances --image-id "${ami:-ami-none}" --instance-type "$INSTANCE_TYPE" \
      --user-data "file://$ud" --count 1 --credit-specification CpuCredits=standard \
      --metadata-options HttpTokens=required,HttpEndpoint=enabled \
      --block-device-mappings "DeviceName=/dev/sda1,Ebs={VolumeSize=$DISK_GB,VolumeType=gp3,DeleteOnTermination=true}" \
      --tag-specifications "ResourceType=instance,Tags=[$TAGS]" "ResourceType=volume,Tags=[$TAGS]"
  rm -f "$ud"
  [ "$USE_EIP" = 1 ] && dry "allocate-address" ec2 allocate-address --domain vpc
  local id; id=$(instance_id || true)
  if [ -n "$id" ]; then
    dry "stop-instances" ec2 stop-instances --instance-ids "$id"
    dry "terminate-instances" ec2 terminate-instances --instance-ids "$id"
  fi
  if bedrock_wanted; then
    echo "bedrock:   $BEDROCK_ROLE would be created (role + instance profile, Project=$PROJECT_TAG); allowed resources:"
    bedrock_resource_arns | sort -u | sed 's/^/             /'
    echo "           existing role: $(bedrock_role_exists && echo yes || echo no)"
  fi
  local eip; eip=$(eip_alloc || true)
  if [ -n "$eip" ]; then
    echo "elastic IP: reserved ($eip), so 'up' lands on https://$(sslip_host "$(eip_public_ip "$eip")")"
  else
    echo "elastic IP: none yet ('reserve-ip' allocates one now; 'up' does it otherwise)"
  fi
  echo "Nothing was launched. 'up' would cost about USD $PRICE_INSTANCE_HOUR/h (instance) + $PRICE_IPV4_HOUR/h (IPv4) + disk."
  echo "'down' keeps the Elastic IP (USD $PRICE_IPV4_HOUR/h idle, about USD $(python3 -c "print(f'{$PRICE_IPV4_HOUR * 24:.2f}')")/day); RELEASE_EIP=1 or 'destroy' releases it."
}

cmd_up() {
  need_tools
  command -v git >/dev/null || die "git is needed to package the code"
  check_env_file
  if [ -n "${DB_SNAPSHOT:-}" ]; then [ -s "$DB_SNAPSHOT" ] || die "DB_SNAPSHOT=$DB_SNAPSHOT: file not found or empty"; fi
  confirm_account "create a $INSTANCE_TYPE instance, security group, key pair$([ "$USE_EIP" = 1 ] && echo ", Elastic IP")$(bedrock_wanted && echo ", IAM role + instance profile $BEDROCK_ROLE (Bedrock invoke only)") (tag Project=$PROJECT_TAG)"
  local vpc ip sg id state pub host tmp
  vpc=$(default_vpc); [ -n "$vpc" ] || die "no default VPC in $REGION"
  ip=$(my_ip); [ -n "$ip" ] || die "could not find your public IP (checkip.amazonaws.com)"
  ensure_key_pair
  sg=$(ensure_security_group "$vpc" "$ip")
  if bedrock_wanted; then ensure_bedrock_role; fi

  id=$(instance_id)
  if [ -z "$id" ]; then
    id=$(launch_instance "$sg")
  else
    state=$(instance_field "$id" State.Name)
    say "instance $id is $state"
    if [ "$state" = "stopping" ]; then ec2 wait instance-stopped --instance-ids "$id"; state=stopped; fi
    [ "$state" = "stopped" ] && ec2 start-instances --instance-ids "$id" >/dev/null
  fi
  ec2 wait instance-running --instance-ids "$id"
  [ "$USE_EIP" = 1 ] && ensure_eip "$id"
  if bedrock_wanted; then attach_bedrock_role "$id"; fi
  pub=$(instance_field "$id" PublicIpAddress); [ -n "$pub" ] || die "instance $id has no public IP"
  host=$(sslip_host "$pub")
  say "instance $id running at $pub"

  wait_ssh "$pub"
  say "waiting for user-data (swap + Docker, first boot only: ~2 min)"
  # cloud-init can report "degraded" (exit 2) while our script still finishes, so wait for the marker file itself
  # (up to 10 min) and, if it never appears, print the tail of the boot log instead of failing silently.
  if ! remote "$pub" 'sudo cloud-init status --wait >/dev/null 2>&1; for _ in $(seq 1 120); do
                        test -f /var/lib/calibrada-docker-ready && exit 0; sleep 5; done; exit 1'; then
    warn "user-data did not finish; last lines of /var/log/cloud-init-output.log:"
    remote "$pub" 'sudo tail -n 25 /var/log/cloud-init-output.log' >&2 || true
    die "first-boot setup failed on $pub (see the log above)"
  fi

  say "shipping $GIT_REF and $ENV_FILE"
  git -C "$REPO_ROOT" archive --format=tar "$GIT_REF" | remote "$pub" 'mkdir -p ~/autocv && tar -x -C ~/autocv'
  tmp=$(mktemp); render_env "$host" "$tmp"
  remote "$pub" 'umask 077; cat > ~/autocv/.env' < "$tmp"; rm -f "$tmp"

  say "docker compose up (first build ~5-8 min on a t3.small)"
  remote "$pub" 'cd ~/autocv && sudo docker compose -f infra/docker-compose.yml --env-file .env up -d --build \
                 && sudo docker image prune -f >/dev/null'
  if [ -n "${DB_SNAPSHOT:-}" ]; then ship_db "$pub" "$DB_SNAPSHOT"; fi

  say "waiting for https://$host/health (Caddy may need a minute for the certificate)"
  if wait_health "https://$host" 40; then echo "  /health OK"
  else
    warn "https://$host/health not answering yet: ssh in and check 'docker compose logs caddy api'"
  fi
  cat <<EOF

  URL:            https://$host
  Google origin:  https://$host   (Google Cloud console > Credentials > the Web client > Authorized JavaScript origins)
  SSH:            ssh -o IdentitiesOnly=yes -i $KEY_FILE ubuntu@$pub
  Deck:           https://$host/slides/deck.html
  Stop billing:   $0 down   (keeps the Elastic IP; then $0 destroy after the presentation)
EOF
}

cmd_status() {
  need_tools
  local id vpc
  id=$(instance_id); vpc=$(default_vpc)
  if [ -z "$id" ]; then
    echo "no $NAME instance in $REGION"
  else
    local state type pub launch vol
    state=$(instance_field "$id" State.Name); type=$(instance_field "$id" InstanceType)
    pub=$(instance_field "$id" PublicIpAddress); launch=$(instance_field "$id" LaunchTime)
    echo "instance:  $id  $type  $state"
    [ -n "$pub" ] && echo "URL:       https://$(sslip_host "$pub")"
    vol=$(instance_field "$id" 'BlockDeviceMappings[0].Ebs.VolumeId')
    local vol_created
    vol_created=$(none_to_empty "$(ec2 describe-volumes --volume-ids "$vol" --query 'Volumes[0].CreateTime' --output text)")
    python3 - "$state" "$launch" "$vol_created" "$DISK_GB" "$PRICE_INSTANCE_HOUR" "$PRICE_GP3_GB_MONTH" <<'PY'
import sys
from datetime import datetime, timezone
state, launch, vol_created, disk_gb, p_inst, p_gb = sys.argv[1:7]
now = datetime.now(timezone.utc)
hours = lambda t: max(0.0, (now - datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 3600) if t else 0.0
run_h = hours(launch) if state in ("pending", "running") else 0.0
disk_h = hours(vol_created)
compute = run_h * float(p_inst)
disk = disk_h * float(disk_gb) * float(p_gb) / 730
print(f"running:   {run_h:.1f} h since the last start -> ~USD {compute:.2f} compute")
print(f"disk:      {disk_h:.1f} h ({disk_gb} GB gp3) -> ~USD {disk:.2f}")
PY
  fi
  local alloc
  alloc=$(eip_alloc)
  if [ -n "$alloc" ]; then
    local eip_ip; eip_ip=$(eip_public_ip "$alloc")
    echo "elastic IP: $alloc $eip_ip ($([ -n "$(eip_association "$alloc")" ] && echo associated || echo "kept, not associated")), billed ~USD $PRICE_IPV4_HOUR/h either way"
    echo "deck:      https://$(sslip_host "$eip_ip")/slides/deck.html"
  elif [ -n "$id" ] && [ "$(instance_field "$id" State.Name)" = "running" ]; then
    echo "public IP: auto-assigned (billed ~USD $PRICE_IPV4_HOUR/h while running)"
  fi
  [ -n "$vpc" ] && [ -n "$(sg_id "$vpc")" ] && echo "security group: $(sg_id "$vpc") (free)"
  echo "Estimates use on-demand list prices; the Billing console is the source of truth (and credits may cover it)."
}

# Stop the instance; keep the tagged Elastic IP (disassociated) so the URL and the Google origin survive, unless
# RELEASE_EIP=1. A kept IP is billed while idle; `destroy` releases it with everything else.
cmd_down() {
  need_tools
  local id alloc assoc
  id=$(instance_id)
  if [ -n "$id" ]; then
    say "stopping $id"
    ec2 stop-instances --instance-ids "$id" >/dev/null
    ec2 wait instance-stopped --instance-ids "$id"
  else
    echo "no $NAME instance in $REGION"
  fi
  alloc=$(eip_alloc)
  if [ -n "$alloc" ]; then
    assoc=$(eip_association "$alloc")
    if [ -n "$assoc" ]; then
      say "disassociating Elastic IP $alloc"
      ec2 disassociate-address --association-id "$assoc"
    fi
    if [ "${RELEASE_EIP:-0}" = 1 ]; then
      say "releasing Elastic IP $alloc (RELEASE_EIP=1): the next 'up' gets a new address and URL"
      ec2 release-address --allocation-id "$alloc"
      alloc=""
    else
      echo "kept Elastic IP $alloc ($(eip_public_ip "$alloc")): billed ~USD $PRICE_IPV4_HOUR/h while idle. RELEASE_EIP=1 $0 down releases it."
    fi
  fi
  [ -n "$id" ] && echo "stopped. Still billed: the ${DISK_GB} GB disk$( [ -n "$alloc" ] && echo " and the Elastic IP"). '$0 destroy' removes everything."
  return 0
}

# Allocate (or find) the tagged Elastic IP and print its URL, with no instance. Idempotent.
cmd_reserve_ip() {
  need_tools
  local alloc ip
  alloc=$(eip_alloc)
  if [ -z "$alloc" ]; then
    confirm_account "allocate one Elastic IP (tag Project=$PROJECT_TAG, ~USD $PRICE_IPV4_HOUR/h while not attached to a running instance)"
    alloc=$(allocate_eip)
  else
    echo "already reserved (nothing created)" >&2
  fi
  ip=$(eip_public_ip "$alloc")
  echo "elastic IP: $alloc $ip"
  echo "URL:        https://$(sslip_host "$ip")"
  echo "deck:       https://$(sslip_host "$ip")/slides/deck.html"
  echo "cost:       ~USD $PRICE_IPV4_HOUR/h idle (about USD $(python3 -c "print(f'{$PRICE_IPV4_HOUR * 24:.2f}')")/day); '$0 destroy' or RELEASE_EIP=1 $0 down releases it"
}

# Removes everything this script creates, found by the Project tag (not just by name), then verifies.
destroy_all() {
  local ids alloc sgs keys id a assoc g k
  ids=$(ec2 describe-instances --output text --query 'Reservations[].Instances[].InstanceId' \
          --filters "Name=tag:Project,Values=$PROJECT_TAG" Name=instance-state-name,Values=pending,running,stopping,stopped)
  alloc=$(ec2 describe-addresses --filters "Name=tag:Project,Values=$PROJECT_TAG" --query 'Addresses[].AllocationId' --output text)
  sgs=$(ec2 describe-security-groups --filters "Name=tag:Project,Values=$PROJECT_TAG" --query 'SecurityGroups[].GroupId' --output text)
  keys=$(ec2 describe-key-pairs --filters "Name=tag:Project,Values=$PROJECT_TAG" --query 'KeyPairs[].KeyName' --output text)
  echo "Deleting in $REGION (account $ACCOUNT_ID): iam role=$(bedrock_role_exists && echo "$BEDROCK_ROLE" || echo none) instances=${ids:-none} eip=${alloc:-none} sg=${sgs:-none} key pairs=${keys:-none}" >&2
  if [ -n "$ids" ]; then
    say "terminating $ids"
    # shellcheck disable=SC2086  # word-splitting of the id list is intended
    ec2 terminate-instances --instance-ids $ids >/dev/null
    # shellcheck disable=SC2086
    ec2 wait instance-terminated --instance-ids $ids
  fi
  destroy_bedrock_role
  for a in $alloc; do
    assoc=$(none_to_empty "$(ec2 describe-addresses --allocation-ids "$a" --query 'Addresses[0].AssociationId' --output text)")
    if [ -n "$assoc" ]; then ec2 disassociate-address --association-id "$assoc"; fi
    say "releasing Elastic IP $a"
    ec2 release-address --allocation-id "$a"
  done
  for g in $sgs; do
    say "deleting security group $g"
    for _ in $(seq 1 18); do   # the network interface takes a moment to detach after termination
      ec2 delete-security-group --group-id "$g" 2>/dev/null && break
      sleep 10
    done
  done
  for k in $keys; do
    say "deleting key pair $k"
    ec2 delete-key-pair --key-name "$k"
  done
  rm -f "$KNOWN_HOSTS"
  local left; left=$(leftovers)
  if [ -n "$left" ]; then
    printf 'STILL PRESENT (tag Project=%s):\n%s\n' "$PROJECT_TAG" "$left" >&2
    return 1
  fi
  echo "verified: nothing tagged Project=$PROJECT_TAG is left in $REGION (account $ACCOUNT_ID)." >&2
  [ -f "$KEY_FILE" ] && echo "The local key file $KEY_FILE is now useless; delete it by hand." >&2
  return 0
}

cmd_destroy() {
  need_tools
  local answer
  echo "This deletes EVERYTHING tagged Project=$PROJECT_TAG in $REGION, account $ACCOUNT_ID (profile ${AWS_PROFILE:-<default>}), including disks and data." >&2
  if [ "${YES:-0}" != 1 ]; then
    read -r -p "Type the name '$NAME' to confirm: " answer
    [ "$answer" = "$NAME" ] || die "not confirmed; nothing deleted"
  fi
  destroy_all || die "destroy left resources behind (listed above); fix by hand in the EC2 console"
  echo "done. Check Billing > Bills tomorrow." >&2
}

# One real AI call through the public URL: demo sign-in, then one assistant question. The assistant answers with a
# safe fallback when the model is unreachable, so the check is that it chose a tool (a model decision) and that
# /health reports the Bedrock provider. Proves the instance role can invoke the configured model.
smoke_ai() {
  local base="$1" health tok out
  health=$(curl -fsS --max-time 15 "$base/health" 2>/dev/null || true)
  grep -q '"llm_provider":"bedrock"' <<<"$health" || grep -q '"embedder":"bedrock_titan"' <<<"$health" \
    || { echo "  ai       FAIL  /health does not report bedrock (llm_provider / embedder)" >&2; return 1; }
  tok=$(curl -fsS --max-time 20 -X POST "$base/v1/auth/demo" -H 'content-type: application/json' -d '{"user":"ana"}' 2>/dev/null \
        | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])' 2>/dev/null || true)
  [ -n "$tok" ] || { echo "  ai       FAIL  demo sign-in failed (DEMO_LOGIN=true in the env file?)" >&2; return 1; }
  out=$(curl -fsS --max-time 120 -X POST "$base/v1/agent/ask" -H "Authorization: Bearer $tok" \
        -H 'content-type: application/json' -d '{"question":"Which hybrid jobs in Ottawa match me?"}' 2>/dev/null || true)
  if python3 -c 'import sys,json; d=json.load(sys.stdin); sys.exit(0 if d.get("tools_used") and d.get("answer") else 1)' <<<"$out" 2>/dev/null; then
    echo "  ai       OK    the assistant answered through Bedrock ($(env_get LLM_MODEL), instance role)"
  else
    echo "  ai       FAIL  the assistant gave no model-driven answer (role policy, region or model id?)" >&2
    return 1
  fi
}

# Posting count and cached-embedding count, from the instance's database over SSH (skipped with SMOKE_URL).
smoke_db() {
  [ -z "${SMOKE_URL:-}" ] && [ -f "$KEY_FILE" ] || { echo "  db       -     counts skipped (SMOKE_URL or no SSH key)"; return 0; }
  local id pub out postings cached
  id=$(instance_id); pub=$([ -n "$id" ] && instance_field "$id" PublicIpAddress || true)
  [ -n "$pub" ] || { echo "  db       -     counts skipped (no running instance)"; return 0; }
  out=$(db_counts "$pub" || true)
  postings=$(awk '$1 == "postings_active" {print $2}' <<<"$out")
  cached=$(awk '$1 == "embedding_cache" {printf "%s%s=%s", sep, $2, $3; sep=", "}' <<<"$out")
  if [ "${postings:-0}" -gt 0 ]; then
    echo "  db       OK    $postings active postings; cached embeddings: ${cached:-none}"
  else
    echo "  db       FAIL  no active postings in the database" >&2; return 1
  fi
}

cmd_smoke() {
  need_tools
  local base rc=0
  base=$(public_url) || die "no running instance with a public IP (set SMOKE_URL to test another URL)"
  say "smoke test $base"
  if h=$(curl -fsS --max-time 15 "$base/health"); then echo "  /health  OK  $h" | cut -c1-200
    local red; red=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("redaction","-"))' <<<"$h" 2>/dev/null || echo "-")
    if redact_wanted; then
      if [ "$red" = "rules+llm" ]; then echo "  redaction OK  $red ($(redact_model), $(redact_region))"
      else echo "  redaction FAIL  server reports '$red', expected rules+llm" >&2; rc=1; fi
    else echo "  redaction     $red (second pass off)"; fi
  else echo "  /health  FAIL" >&2; rc=1; fi
  local page; page=$(curl -fsS --max-time 15 "$base/" 2>/dev/null || true)
  if grep -qi '<html' <<<"$page"; then echo "  frontend OK  (HTML at /)"
  else echo "  frontend FAIL" >&2; rc=1; fi
  local deck; deck=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "$base/slides/deck.html" 2>/dev/null || true)
  if [ "$deck" = 200 ]; then echo "  deck     OK  ($base/slides/deck.html)"
  else echo "  deck     FAIL  /slides/deck.html answered ${deck:-nothing} (is docs/slides mounted into caddy?)" >&2; rc=1; fi
  if llm_bedrock_wanted; then smoke_ai "$base" || rc=1; fi
  smoke_db || rc=1
  [ "$rc" = 0 ] && echo "smoke: PASS" || echo "smoke: FAIL" >&2
  return "$rc"
}

# Rehearsal: up -> health -> smoke -> destroy. The EXIT trap runs destroy on success, failure, Ctrl-C and kill.
cmd_test_cycle() {
  need_tools
  confirm_account "REHEARSAL: create everything, smoke-test it, then destroy it again (about 15 min, a few cents)"
  YES=1   # confirmed once here; the nested up/destroy must not prompt again
  CYCLE_RC=1
  trap cycle_cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  cmd_up
  local base; base=$(public_url) || die "no public URL after up"
  wait_health "$base" 40 || die "$base/health never answered"
  cmd_smoke
  CYCLE_RC=0
}

cycle_cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  [ "$CYCLE_RC" = 0 ] && rc=0
  set +e
  say "test-cycle: destroying everything (runs on success and on failure)"
  if ! destroy_all; then
    echo "FATAL: destroy did not finish cleanly. Run: AWS_PROFILE=${AWS_PROFILE:-?} $0 destroy" >&2
    rc=1
  fi
  [ "$rc" = 0 ] && echo "test-cycle: PASS (created, smoke-tested, destroyed, verified)" >&2 || echo "test-cycle: FAIL (resources were still destroyed)" >&2
  exit "$rc"
}

case "${1:-}" in
  plan) cmd_plan ;;
  reserve-ip) cmd_reserve_ip ;;
  up) cmd_up ;;
  status) cmd_status ;;
  down) cmd_down ;;
  destroy) cmd_destroy ;;
  smoke) cmd_smoke ;;
  test-cycle) cmd_test_cycle ;;
  ship-db) cmd_ship_db "${2:-}" ;;
  *) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
