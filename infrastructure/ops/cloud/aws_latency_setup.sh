#!/usr/bin/env bash
set -euo pipefail

REGION="${AWS_REGION:-ap-south-1}"
INSTANCE_TYPE="${VOID_SYSTEMS_INSTANCE_TYPE:-c6in.2xlarge}"
PLACEMENT_GROUP="${VOID_SYSTEMS_PLACEMENT_GROUP:-hft-trading}"
AMI_ID="${VOID_SYSTEMS_AMI_ID:-}"
KEY_NAME="${VOID_SYSTEMS_KEY_NAME:-}"
SUBNET_ID="${VOID_SYSTEMS_SUBNET_ID:-}"
SECURITY_GROUP_ID="${VOID_SYSTEMS_SECURITY_GROUP_ID:-}"
DRY_RUN="${VOID_SYSTEMS_AWS_DRY_RUN:-true}"

if [[ "${1:-}" == "--apply" ]]; then
  DRY_RUN=false
fi

run() {
  printf '+ %s\n' "$*"
  if [[ "${DRY_RUN}" == "false" ]]; then
    eval "$@"
  fi
}

printf 'VOID SYSTEMS AWS Mumbai latency setup region=%s instance=%s dry_run=%s\n' \
  "${REGION}" "${INSTANCE_TYPE}" "${DRY_RUN}"

if ! command -v aws >/dev/null 2>&1; then
  printf 'aws CLI is required\n' >&2
  exit 2
fi

run "aws ec2 create-placement-group --region '${REGION}' --group-name '${PLACEMENT_GROUP}' --strategy cluster 2>/dev/null || true"

if [[ -z "${AMI_ID}" || -z "${KEY_NAME}" || -z "${SUBNET_ID}" || -z "${SECURITY_GROUP_ID}" ]]; then
  printf 'Set VOID_SYSTEMS_AMI_ID, VOID_SYSTEMS_KEY_NAME, VOID_SYSTEMS_SUBNET_ID, and VOID_SYSTEMS_SECURITY_GROUP_ID before --apply.\n'
else
  run "aws ec2 run-instances --region '${REGION}' --image-id '${AMI_ID}' --instance-type '${INSTANCE_TYPE}' --key-name '${KEY_NAME}' --subnet-id '${SUBNET_ID}' --security-group-ids '${SECURITY_GROUP_ID}' --placement GroupName='${PLACEMENT_GROUP}',Tenancy=dedicated --ena-support --metadata-options HttpTokens=required,HttpEndpoint=enabled --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=void-systems-low-latency}]'"
fi

for az in "${REGION}a" "${REGION}b" "${REGION}c"; do
  printf 'Measure Upstox latency from AZ %s after launch:\n' "${az}"
  printf '  hping3 -S -p 443 api.upstox.com -c 100\n'
  printf '  curl -w "%%{time_connect} %%{time_appconnect} %%{time_total}\\n" -o /dev/null -s https://api.upstox.com/v3/user/profile\n'
done

printf 'After instance boot: run void-systems/infrastructure/ops/scripts/os_optimize.sh --apply and void-systems/infrastructure/ops/scripts/network_optimize.sh --apply.\n'
