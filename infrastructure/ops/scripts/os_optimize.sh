#!/usr/bin/env bash
set -euo pipefail

APPLY=false
TRADING_CORES="${TRADING_CORES:-0,1,2,3}"
HOUSEKEEPING_CPUS="${HOUSEKEEPING_CPUS:-4-15}"
NIC="${VOID_SYSTEMS_NIC:-eth0}"
HUGEPAGES="${VOID_SYSTEMS_HUGEPAGES:-1024}"
SYSCTL_FILE="/etc/sysctl.d/zz-void-systems-low-latency.conf"
LIMITS_FILE="/etc/security/limits.d/99-void-systems-realtime.conf"

if [[ "${1:-}" == "--apply" || "${1:-}" == "-apply" ]]; then
  APPLY=true
fi

require_root() {
  if [[ "${EUID}" -ne 0 ]]; then
    printf 'Run with sudo for --apply. Dry run: %s\n' "$0"
    exit 2
  fi
}

run() {
  printf '+ %s\n' "$*"
  if [[ "${APPLY}" == "true" ]]; then
    eval "$@"
  fi
}

write_file() {
  local path="$1"
  local content="$2"
  printf '%s\n%s\n' "--- ${path} ---" "${content}"
  if [[ "${APPLY}" == "true" ]]; then
    printf '%s\n' "${content}" > "${path}"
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

if [[ "${APPLY}" == "true" ]]; then
  require_root
fi

printf 'VOID SYSTEMS Ubuntu 24 low-latency OS tuning\n'
printf 'mode=%s trading_cores=%s housekeeping_cpus=%s nic=%s\n' "${APPLY}" "${TRADING_CORES}" "${HOUSEKEEPING_CPUS}" "${NIC}"

GRUB_LINE="isolcpus=${TRADING_CORES} nohz_full=${TRADING_CORES} rcu_nocbs=${TRADING_CORES} irqaffinity=${HOUSEKEEPING_CPUS} intel_idle.max_cstate=0 processor.max_cstate=0 numa_balancing=disable nosmt transparent_hugepage=never default_hugepagesz=2M hugepagesz=2M hugepages=${HUGEPAGES}"
if [[ -f /etc/default/grub ]]; then
  run "cp --update=none /etc/default/grub /etc/default/grub.void-systems.bak 2>/dev/null || cp -n /etc/default/grub /etc/default/grub.void-systems.bak"
  # MFT-112: deliberately NOT switched to .venv/bin/python, unlike every
  # other void-systems/infrastructure/ops/scripts/*.sh wrapper. This is bare-metal OS/kernel tuning
  # (GRUB, sysctl, hugepages, IRQ affinity) run once per host, typically
  # as the very first provisioning step -- before this repo's own .venv
  # necessarily exists, and often as a different, unrelated user (root,
  # via sudo) than whoever set up the venv. It never `cd`s into the repo
  # and never imports anything but pathlib (stdlib), so the interpreter-
  # version-drift risk this policy exists to prevent (pandas/numpy/
  # pyarrow disagreeing between two Pythons) does not apply here -- there
  # is no repo dependency to drift on. Forcing .venv/bin/python would
  # make this script fail outright on a fresh host where that path does
  # not exist yet, which is a strictly worse failure mode than using the
  # system python3 every Ubuntu host already has.
  run "python3 - <<'PY'
from pathlib import Path
p = Path('/etc/default/grub')
text = p.read_text()
line = 'GRUB_CMDLINE_LINUX=\"${GRUB_LINE}\"'
remove_prefixes = (
    'isolcpus', 'nohz_full', 'rcu_nocbs', 'irqaffinity',
    'intel_idle.max_cstate', 'processor.max_cstate',
    'numa_balancing', 'transparent_hugepage',
    'default_hugepagesz', 'hugepagesz', 'hugepages',
)
remove_exact = {'nosmt'}

def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('\"', \"'\"):
        return value[1:-1]
    return value

def clean(value):
    out = []
    for token in unquote(value).split():
        if token in remove_exact:
            continue
        key = token.split('=', 1)[0]
        if key in remove_prefixes:
            continue
        out.append(token)
    return ' '.join(out)

rows = text.splitlines()
for i, row in enumerate(rows):
    if row.startswith('GRUB_CMDLINE_LINUX='):
        rows[i] = line
    elif row.startswith('GRUB_CMDLINE_LINUX_DEFAULT='):
        key, value = row.split('=', 1)
        rows[i] = f'{key}=\"{clean(value)}\"'
else:
    if not any(row.startswith('GRUB_CMDLINE_LINUX=') for row in rows):
        rows.append(line)
p.write_text('\\n'.join(rows) + '\\n')
PY"
  run "update-grub"
  run "update-initramfs -u"
else
  printf 'WARN: /etc/default/grub not found; kernel boot params not updated\n'
fi

SYSCTL_CONTENT=$(cat <<'EOF'
vm.nr_hugepages = 1024
vm.swappiness = 0
vm.dirty_ratio = 1
vm.dirty_background_ratio = 1
kernel.numa_balancing = 0
kernel.perf_cpu_time_max_percent = 0
net.core.rmem_max = 134217728
net.core.wmem_max = 134217728
net.core.rmem_default = 134217728
net.core.wmem_default = 134217728
net.core.netdev_max_backlog = 300000
net.core.busy_poll = 50
net.core.busy_read = 50
net.ipv4.tcp_rmem = 4096 87380 134217728
net.ipv4.tcp_wmem = 4096 65536 134217728
net.ipv4.tcp_timestamps = 0
net.ipv4.tcp_sack = 0
net.ipv4.tcp_low_latency = 1
net.ipv4.tcp_slow_start_after_idle = 0
kernel.sched_min_granularity_ns = 10000000
kernel.sched_wakeup_granularity_ns = 15000000
EOF
)
SYSCTL_CONTENT="${SYSCTL_CONTENT/vm.nr_hugepages = 1024/vm.nr_hugepages = ${HUGEPAGES}}"
SYSCTL_CONTENT="$(filter_supported_sysctls "${SYSCTL_CONTENT}")"
write_file "${SYSCTL_FILE}" "${SYSCTL_CONTENT}"
run "sysctl --system"

LIMITS_CONTENT=$(cat <<'EOF'
* soft rtprio 99
* hard rtprio 99
* soft memlock unlimited
* hard memlock unlimited
EOF
)
write_file "${LIMITS_FILE}" "${LIMITS_CONTENT}"

THP_TMPFILES="/etc/tmpfiles.d/void-systems-thp.conf"
THP_TMPFILES_CONTENT=$(cat <<'EOF'
w /sys/kernel/mm/transparent_hugepage/enabled - - - - never
w /sys/kernel/mm/transparent_hugepage/defrag - - - - never
EOF
)
write_file "${THP_TMPFILES}" "${THP_TMPFILES_CONTENT}"
run "systemd-tmpfiles --create '${THP_TMPFILES}' 2>/dev/null || true"

run "swapoff -a"
run "mkdir -p /mnt/hugepages"
if ! mountpoint -q /mnt/hugepages 2>/dev/null; then
  run "mount -t hugetlbfs nodev /mnt/hugepages"
fi
if [[ -w /sys/kernel/mm/transparent_hugepage/enabled || "${APPLY}" != "true" ]]; then
  run "echo never > /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null || true"
fi

for governor in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
  [[ -e "${governor}" ]] || continue
  run "echo performance > '${governor}' 2>/dev/null || true"
done
if [[ -e /sys/devices/system/cpu/intel_pstate/no_turbo || "${APPLY}" != "true" ]]; then
  run "echo 1 > /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || true"
fi
if [[ -e /sys/devices/system/cpu/smt/control || "${APPLY}" != "true" ]]; then
  run "echo off > /sys/devices/system/cpu/smt/control 2>/dev/null || true"
fi

if command -v numactl >/dev/null 2>&1; then
  run "numactl --hardware"
fi
if [[ -e "/sys/class/net/${NIC}/device/numa_node" ]]; then
  NIC_NODE="$(cat "/sys/class/net/${NIC}/device/numa_node" 2>/dev/null || printf unknown)"
  printf 'NIC %s NUMA node: %s\n' "${NIC}" "${NIC_NODE}"
  if [[ "${NIC_NODE}" != "0" && "${NIC_NODE}" != "-1" ]]; then
    printf 'WARN: NIC is not on NUMA node 0; prefer trading cores on node %s or move NIC affinity.\n' "${NIC_NODE}"
  fi
fi

for irq_dir in /proc/irq/[0-9]*; do
  [[ -d "${irq_dir}" ]] || continue
  run "echo f0 > '${irq_dir}/smp_affinity' 2>/dev/null || true"
done

if command -v ethtool >/dev/null 2>&1; then
  run "ethtool -L '${NIC}' combined 4 2>/dev/null || true"
  run "ethtool -C '${NIC}' rx-usecs 0 tx-usecs 0 rx-frames 1 2>/dev/null || true"
fi

printf '\nLaunch example after reboot:\n'
printf '  taskset -c %s numactl --cpunodebind=0 --membind=0 ./build/trading_firm --mode=paper --config=config.yaml --health-port=18081\n' "${TRADING_CORES}"
if [[ "${APPLY}" == "true" ]]; then
  printf '\nApply complete. Reboot is required for GRUB CPU isolation and C-state changes.\n'
else
  printf '\nDry run complete. Re-run with --apply on the target host to apply system changes.\n'
fi
