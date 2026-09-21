#!/usr/bin/env bash
set -euo pipefail

APPLY=false
DEFAULT_NIC="$((ip route show default 2>/dev/null || true) | awk '/default/ {for (i=1; i<=NF; ++i) if ($i=="dev") {print $(i+1); exit}}')"
NIC="${VOID_SYSTEMS_NIC:-${DEFAULT_NIC:-eth0}}"
RX_RING="${VOID_SYSTEMS_NIC_RX_RING:-4096}"
TX_RING="${VOID_SYSTEMS_NIC_TX_RING:-4096}"
IRQ_CORES="${VOID_SYSTEMS_NIC_IRQ_CORES:-4 5 6 7}"

if [[ "${1:-}" == "--apply" ]]; then
  APPLY=true
fi

if [[ "${APPLY}" == "true" && "${EUID}" -ne 0 ]]; then
  printf 'Run with sudo for --apply. Dry run: %s\n' "$0"
  exit 2
fi

run() {
  printf '+ %s\n' "$*"
  if [[ "${APPLY}" == "true" ]]; then
    eval "$@"
  fi
}

filter_supported_sysctls() {
  local input="$1"
  local line key proc
  while IFS= read -r line || [[ -n "${line}" ]]; do
    if [[ "${line}" =~ ^[[:space:]]*([A-Za-z0-9_.]+)[[:space:]]*= ]]; then
      key="${BASH_REMATCH[1]}"
      proc="/proc/sys/${key//./\/}"
      if [[ -e "${proc}" || "${APPLY}" != "true" ]]; then
        printf '%s\n' "${line}"
      else
        printf 'WARN unsupported sysctl skipped: %s\n' "${key}" >&2
      fi
    else
      printf '%s\n' "${line}"
    fi
  done <<< "${input}"
}

printf 'VOID SYSTEMS network latency tuning mode=%s nic=%s\n' "${APPLY}" "${NIC}"

if ! command -v ethtool >/dev/null 2>&1; then
  printf 'ethtool is required for NIC tuning\n' >&2
  exit 2
fi

if [[ ! -d "/sys/class/net/${NIC}" ]]; then
  printf 'NIC not found: %s\n' "${NIC}" >&2
  printf 'Available interfaces:\n' >&2
  ls /sys/class/net >&2
  printf 'Use: sudo VOID_SYSTEMS_NIC=<interface> %s --apply\n' "$0" >&2
  exit 2
fi

run "ethtool -K '${NIC}' tso off gso off gro off lro off 2>/dev/null || true"
run "ethtool -K '${NIC}' rx-checksumming off tx-checksumming off 2>/dev/null || true"
run "ethtool -G '${NIC}' rx '${RX_RING}' tx '${TX_RING}' 2>/dev/null || true"
run "ethtool -C '${NIC}' rx-usecs 0 tx-usecs 0 rx-frames 1 tx-frames 1 2>/dev/null || true"

SYSCTL_FILE="/etc/sysctl.d/zz-void-systems-network.conf"
SYSCTL_CONTENT=$(cat <<'EOF'
net.core.rmem_max = 134217728
net.core.wmem_max = 134217728
net.core.rmem_default = 8388608
net.core.wmem_default = 8388608
net.core.busy_poll = 50
net.core.busy_read = 50
net.core.netdev_max_backlog = 300000
net.ipv4.tcp_low_latency = 1
net.ipv4.tcp_slow_start_after_idle = 0
net.ipv4.tcp_timestamps = 0
net.ipv4.tcp_sack = 0
net.ipv4.tcp_keepalive_time = 10
net.ipv4.tcp_keepalive_intvl = 2
net.ipv4.tcp_keepalive_probes = 3
EOF
)
SYSCTL_CONTENT="$(filter_supported_sysctls "${SYSCTL_CONTENT}")"
printf '%s\n' "${SYSCTL_CONTENT}"
if [[ "${APPLY}" == "true" ]]; then
  printf '%s\n' "${SYSCTL_CONTENT}" > "${SYSCTL_FILE}"
  sysctl --load "${SYSCTL_FILE}"
fi

mapfile -t NIC_IRQS < <(grep -i "${NIC}" /proc/interrupts | awk -F: '{print $1}' | tr -d ' ' || true)
if [[ "${#NIC_IRQS[@]}" -gt 0 ]]; then
  i=0
  for irq in "${NIC_IRQS[@]}"; do
    core="$(awk -v list="${IRQ_CORES}" -v idx="${i}" 'BEGIN{split(list,a," "); print a[(idx % length(a)) + 1]}')"
    mask="$(printf '%x' "$((1 << core))")"
    run "echo '${mask}' > /proc/irq/${irq}/smp_affinity"
    i=$((i + 1))
  done
else
  printf 'WARN: no IRQ rows found for %s in /proc/interrupts\n' "${NIC}"
fi

run "ip route get api.upstox.com 2>/dev/null || true"
run "getent ahostsv4 api.upstox.com 2>/dev/null || true"
run "ethtool -k '${NIC}' 2>/dev/null | grep -E 'tcp-segmentation-offload|generic-segmentation-offload|generic-receive-offload|large-receive-offload|rx-checksumming|tx-checksumming' || true"
run "ethtool -c '${NIC}' 2>/dev/null | grep -E 'rx-usecs|tx-usecs|rx-frames|tx-frames' || true"
run "ethtool -g '${NIC}' 2>/dev/null || true"

printf 'Socket-level tuning is applied in void-systems/apps/trading-core/connectivity/NetworkConfig.hpp and Upstox feed/gateway code.\n'
if [[ "${APPLY}" == "true" ]]; then
  printf 'Apply complete. Verify NIC settings with ethtool -k/-c/-g and sysctl.\n'
else
  printf 'Dry run complete. Re-run with --apply on the target host to apply NIC/sysctl changes.\n'
fi
