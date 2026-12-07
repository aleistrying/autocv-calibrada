#!/usr/bin/env bash
# Demo day on one EC2 instance: launch it, check it, stop it, delete it. Uses the AWS CLI only.
#
#   infra/deploy/demo_day.sh plan      read-only checks + AWS --dry-run of every create call (launches nothing)
#   infra/deploy/demo_day.sh up        launch (or start) the instance, ship the code and .env, run compose
#   infra/deploy/demo_day.sh status    state, URL and an estimated cost so far
#   infra/deploy/demo_day.sh down      stop the instance (no compute charge; disk and public IP still billed)
#   infra/deploy/demo_day.sh destroy   terminate, release the Elastic IP, delete the security group and key pair
#
# Settings (environment variables, all optional):
#   AWS_PROFILE      which AWS CLI profile to use (default: the CLI's default)
#   REGION           ca-central-1          INSTANCE_TYPE   t3.small         DISK_GB   20
#   NAME             calibrada-demo (Name tag, security group, key pair)
#   USE_EIP          1 = allocate an Elastic IP so the sslip.io URL and Google origin survive stop/start
#   ENV_FILE         infra/deploy/demo.env (git-ignored): the server's .env; SITE_ADDRESS and CORS_ORIGINS
#                    are filled in by this script
#   GIT_REF          HEAD: the commit that is shipped (git archive, so uncommitted changes are not sent)
#   KEY_FILE         ~/.ssh/<NAME>.pem (created with the key pair when missing)
#   YES              1 = skip the confirmation prompt of destroy
#
# Why the code and .env go over SSH and not in user-data: the repository is private (the server has no
# GitHub credentials) and user-data is readable by anyone with EC2 console access and from inside the
# instance's metadata service, so secrets never go there. User-data only installs swap and Docker.
# Full checklists (before and after): infra/deploy/README.md, section "Demo day".
set -euo pipefail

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

need_tools() {
  command -v aws >/dev/null || die "the AWS CLI is not installed (https://docs.aws.amazon.com/cli/)"
  command -v python3 >/dev/null || die "python3 is needed for the cost estimate"
  aws sts get-caller-identity --query Arn --output text >/dev/null 2>&1 \
    || die "AWS credentials are missing or expired (aws configure / aws sso login)"
}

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

# ---------------------------------------------------------------- .env checks (values are never printed)

env_get() { grep -m1 "^$1=" "$ENV_FILE" 2>/dev/null | cut -d'=' -f2- | sed 's/[[:space:]]*#.*$//' || true; }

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
  case "$(env_get LLM_PROVIDER)" in
    ""|fake) warn "LLM_PROVIDER is fake: answers are deterministic placeholders" ;;
    openai_compat) [ -n "$(env_get LLM_API_KEY)" ] || warn "LLM_PROVIDER=openai_compat but LLM_API_KEY is empty" ;;
  esac
}

# Copy of ENV_FILE with the host-dependent lines set for this IP. DEV_MODE is always false on a public
# server: users never get the Lab or the scoring internals (ADMIN_EMAILS still open the Lab).
render_env() {
  local host="$1" out="$2"
  grep -v -E '^(SITE_ADDRESS|CORS_ORIGINS|DATABASE_URL|DEV_MODE)=' "$ENV_FILE" > "$out"
  printf 'SITE_ADDRESS=%s\nCORS_ORIGINS=https://%s\nDEV_MODE=false\n' "$host" "$host" >> "$out"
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
          -o ConnectTimeout=8 -o ServerAliveInterval=20 -o BatchMode=yes)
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

ensure_eip() {
  local id="$1" alloc
  alloc=$(eip_alloc)
  if [ -z "$alloc" ]; then
    say "allocating an Elastic IP"
    alloc=$(ec2 allocate-address --domain vpc \
              --tag-specifications "ResourceType=elastic-ip,Tags=[$TAGS]" --query AllocationId --output text)
  fi
  ec2 associate-address --instance-id "$id" --allocation-id "$alloc" --allow-reassociation >/dev/null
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
  echo "Nothing was launched. 'up' would cost about USD $PRICE_INSTANCE_HOUR/h (instance) + $PRICE_IPV4_HOUR/h (IPv4) + disk."
}

cmd_up() {
  need_tools
  command -v git >/dev/null || die "git is needed to package the code"
  check_env_file
  local vpc ip sg id state pub host tmp
  vpc=$(default_vpc); [ -n "$vpc" ] || die "no default VPC in $REGION"
  ip=$(my_ip); [ -n "$ip" ] || die "could not find your public IP (checkip.amazonaws.com)"
  ensure_key_pair
  sg=$(ensure_security_group "$vpc" "$ip")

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
  pub=$(instance_field "$id" PublicIpAddress); [ -n "$pub" ] || die "instance $id has no public IP"
  host=$(sslip_host "$pub")
  say "instance $id running at $pub"

  wait_ssh "$pub"
  say "waiting for user-data (swap + Docker, first boot only: ~2 min)"
  remote "$pub" 'sudo cloud-init status --wait >/dev/null; test -f /var/lib/calibrada-docker-ready'

  say "shipping $GIT_REF and $ENV_FILE"
  git -C "$REPO_ROOT" archive --format=tar "$GIT_REF" | remote "$pub" 'mkdir -p ~/autocv && tar -x -C ~/autocv'
  tmp=$(mktemp); render_env "$host" "$tmp"
  remote "$pub" 'umask 077; cat > ~/autocv/.env' < "$tmp"; rm -f "$tmp"

  say "docker compose up (first build ~5-8 min on a t3.small)"
  remote "$pub" 'cd ~/autocv && sudo docker compose -f infra/docker-compose.yml --env-file .env up -d --build \
                 && sudo docker image prune -f >/dev/null'

  say "smoke test (Caddy may need a minute for the certificate)"
  local ok=0
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 5 "https://$host/health" >/dev/null 2>&1; then ok=1; break; fi
    sleep 5
  done
  if [ "$ok" = 1 ]; then echo "  /health OK"
  else warn "https://$host/health not answering yet: ssh in and check 'docker compose logs caddy api'"; fi
  cat <<EOF

  URL:            https://$host
  Google origin:  https://$host   (Google Cloud console > Credentials > the Web client > Authorized JavaScript origins)
  SSH:            ssh -i $KEY_FILE ubuntu@$pub
  Stop billing:   $0 down   (then $0 destroy after the presentation)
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
    echo "elastic IP: $alloc allocated (billed ~USD $PRICE_IPV4_HOUR/h even while the instance is stopped)"
  elif [ -n "$id" ] && [ "$(instance_field "$id" State.Name)" = "running" ]; then
    echo "public IP: auto-assigned (billed ~USD $PRICE_IPV4_HOUR/h while running)"
  fi
  [ -n "$vpc" ] && [ -n "$(sg_id "$vpc")" ] && echo "security group: $(sg_id "$vpc") (free)"
  echo "Estimates use on-demand list prices; the Billing console is the source of truth (and credits may cover it)."
}

cmd_down() {
  need_tools
  local id; id=$(instance_id)
  [ -n "$id" ] || { echo "no $NAME instance in $REGION"; return; }
  say "stopping $id"
  ec2 stop-instances --instance-ids "$id" >/dev/null
  ec2 wait instance-stopped --instance-ids "$id"
  echo "stopped. Still billed: the ${DISK_GB} GB disk$( [ -n "$(eip_alloc)" ] && echo " and the Elastic IP"). '$0 destroy' removes both."
}

cmd_destroy() {
  need_tools
  local id alloc vpc sg answer
  id=$(instance_id); alloc=$(eip_alloc); vpc=$(default_vpc); sg=$( [ -n "$vpc" ] && sg_id "$vpc" || true)
  echo "This deletes, in $REGION: instance=${id:-none} (and its disk and data) eip=${alloc:-none} sg=${sg:-none} key pair=$KEY_NAME"
  if [ "${YES:-0}" != 1 ]; then
    read -r -p "Type the name '$NAME' to confirm: " answer
    [ "$answer" = "$NAME" ] || die "not confirmed; nothing deleted"
  fi
  if [ -n "$id" ]; then
    say "terminating $id"
    ec2 terminate-instances --instance-ids "$id" >/dev/null
    ec2 wait instance-terminated --instance-ids "$id"
  fi
  if [ -n "$alloc" ]; then
    local assoc
    assoc=$(none_to_empty "$(ec2 describe-addresses --allocation-ids "$alloc" --query 'Addresses[0].AssociationId' --output text)")
    [ -n "$assoc" ] && ec2 disassociate-address --association-id "$assoc"
    say "releasing Elastic IP $alloc"
    ec2 release-address --allocation-id "$alloc"
  fi
  if [ -n "$sg" ]; then
    say "deleting security group $sg"
    for _ in $(seq 1 12); do   # the network interface takes a moment to detach after termination
      ec2 delete-security-group --group-id "$sg" 2>/dev/null && break
      sleep 10
    done
  fi
  if [ "$KEY_NAME" = "$NAME" ] && ec2 describe-key-pairs --key-names "$KEY_NAME" >/dev/null 2>&1; then
    say "deleting key pair $KEY_NAME (the local file $KEY_FILE stays; delete it by hand)"
    ec2 delete-key-pair --key-name "$KEY_NAME"
  fi
  rm -f "$KNOWN_HOSTS"
  echo "done. Run '$0 status' to confirm nothing is left, and check Billing > Bills tomorrow."
}

case "${1:-}" in
  plan) cmd_plan ;;
  up) cmd_up ;;
  status) cmd_status ;;
  down) cmd_down ;;
  destroy) cmd_destroy ;;
  *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
