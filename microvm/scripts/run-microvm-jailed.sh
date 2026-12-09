#!/usr/bin/env bash
set -euo pipefail

usage() { echo "Usage: $(basename "$0") <application> <up|down>" >&2; exit 1; }
[[ $# -eq 2 ]] || usage
APP="$1"; ACTION="$2"
case "$ACTION" in up|down) ;; *) echo "Unknown action: $ACTION" >&2; exit 1 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG="$ROOT_DIR/config/${APP}.json"
NET_SCRIPT="$ROOT_DIR/network/network.sh"
[[ -f "$CONFIG" ]] || { echo "Config not found: $CONFIG" >&2; exit 1; }
[[ -f "$NET_SCRIPT" ]] || { echo "Network script not found: $NET_SCRIPT" >&2; exit 1; }

require_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "Missing command: $1" >&2; exit 1; }; }
require_cmd jq

cfg() { jq -r "$1" "$CONFIG"; }
now_ms() { date +%s%3N; }
iso_now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

PORT="$(cfg '.runtime.host_port')"
TAP="$(cfg '.runtime.tap')"
VULN_ENABLED=false
if [[ "${ENABLE_VULN:-0}" == "1" || "$(cfg '.runtime.enable_vuln // false')" == "true" ]]; then
  VULN_ENABLED=true
fi

UID_="$(cfg '.hardening.uid')"
GID_="$(cfg '.hardening.gid')"
CHROOT_BASE="$(cfg '.hardening.chroot_base')"
NEW_PID_NS="$(cfg '.hardening.new_pid_ns')"

JAIL_DIR="${CHROOT_BASE}/firecracker/${APP}"
JAIL_ROOT="${JAIL_DIR}/root"
API_SOCK_HOST="${JAIL_ROOT}/api.sock"
PID_FILE_HOST="${JAIL_ROOT}/firecracker.pid"

LOG_DIR="$ROOT_DIR/logs/$APP"
mkdir -p "$LOG_DIR"
JAILER_LOG="$LOG_DIR/jailer.out"
METRICS_FILE="$LOG_DIR/metrics.json"
HEALTH_URL="http://127.0.0.1:${PORT}/health"; TIMEOUT=90

fc_pid() { sudo cat "$PID_FILE_HOST" 2>/dev/null || true; }

stop_fc() {
  local pid; pid="$(fc_pid)"
  if [[ -n "$pid" ]] && sudo kill -0 "$pid" 2>/dev/null; then
    sudo kill "$pid" 2>/dev/null || true
    sleep 1
    sudo kill -9 "$pid" 2>/dev/null || true
  fi
  sudo pkill -f "/firecracker --id ${APP}" 2>/dev/null || true
}

remove_jail() {
  sudo rm -rf "$JAIL_DIR"
  sudo rmdir "/sys/fs/cgroup/firecracker/${APP}" 2>/dev/null || true
}

do_down() {
  stop_fc
  "$NET_SCRIPT" "$APP" down >/dev/null 2>&1 || true
  remove_jail
  echo "${APP} (jailed) stopped."
}

prepare_cgroups() {
  sudo mkdir -p /sys/fs/cgroup/firecracker
  echo '+cpu +memory +pids' | sudo tee /sys/fs/cgroup/firecracker/cgroup.subtree_control >/dev/null
}

prepare_jail() {
  echo "== Preparing jail ${JAIL_ROOT} =="
  sudo mkdir -p "$JAIL_ROOT"
  sudo cp "$ROOT_DIR/images/kernel/vmlinux" "$JAIL_ROOT/kernel"
  sudo cp "$ROOT_DIR/images/rootfs/${APP}.ext4" "$JAIL_ROOT/rootfs.ext4"
  sudo cp "$ROOT_DIR/images/data/${APP}-data.ext4" "$JAIL_ROOT/data.ext4"
  sudo chown "${UID_}:${GID_}" "$JAIL_ROOT/rootfs.ext4" "$JAIL_ROOT/data.ext4"
  sudo chmod 0444 "$JAIL_ROOT/kernel" "$JAIL_ROOT/rootfs.ext4"
  sudo chmod 0644 "$JAIL_ROOT/data.ext4"
  sudo rm -rf "$JAIL_ROOT/dev"
  sudo rm -f "$JAIL_ROOT/firecracker.pid" "$JAIL_ROOT/api.sock" "$JAIL_ROOT/firecracker.log"
  sudo touch "$JAIL_ROOT/firecracker.log"
  sudo chown "${UID_}:${GID_}" "$JAIL_ROOT/firecracker.log"
}

start_jailer() {
  local fc_bin jailer_bin
  fc_bin="$(command -v firecracker)"
  jailer_bin="$(command -v jailer)"
  local args=(
    --id "$APP"
    --exec-file "$fc_bin"
    --uid "$UID_"
    --gid "$GID_"
    --chroot-base-dir "$CHROOT_BASE"
    --cgroup-version 2
  )
  [[ "$NEW_PID_NS" == "true" ]] && args+=(--new-pid-ns)

  local name value
  while IFS=$'\t' read -r name value; do
    [[ -n "$name" ]] && args+=(--resource-limit "${name}=${value}")
  done < <(jq -r '.hardening.resource_limits // {} | to_entries[] | [.key, .value] | @tsv' "$CONFIG")

  local key val
  while IFS=$'\t' read -r key val; do
    [[ -n "$key" ]] && args+=(--cgroup "${key}=${val}")
  done < <(jq -r '.hardening.cgroups // {} | to_entries[] | [.key, .value] | @tsv' "$CONFIG")

  echo "== Starting Firecracker via jailer (uid ${UID_}, pid-ns new) =="
  : >"$JAILER_LOG"
  sudo "$jailer_bin" "${args[@]}" -- \
    --api-sock /api.sock --log-path /firecracker.log --level Info --show-level \
    >"$JAILER_LOG" 2>&1 &
}

wait_socket() {
  local i=0
  while (( i < 150 )); do
    sudo test -S "$API_SOCK_HOST" && return 0
    sleep 0.1; i=$((i+1))
  done
  return 1
}

api_put() {
  local endpoint="$1" body="$2"
  sudo curl --unix-socket "$API_SOCK_HOST" -fsS -X PUT "http://localhost/${endpoint}" \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$body" >/dev/null
}

configure_api() {
  local drive id iface
  local boot_filter='.api["boot-source"] | .kernel_image_path="/kernel"'
  if [[ "$VULN_ENABLED" == "true" ]]; then
    boot_filter='.api["boot-source"] | .kernel_image_path="/kernel" | .boot_args += " LAB_VULN=1"'
  fi
  api_put "boot-source" "$(jq -c "$boot_filter" "$CONFIG")"
  api_put "machine-config" \
    "$(jq -c '.api["machine-config"]' "$CONFIG")"

  while IFS= read -r drive; do
    id="$(printf '%s' "$drive" | jq -r '.drive_id')"
    if [[ "$id" == "rootfs" ]]; then
      drive="$(printf '%s' "$drive" | jq -c '.path_on_host="/rootfs.ext4"')"
    else
      drive="$(printf '%s' "$drive" | jq -c '.path_on_host="/data.ext4"')"
    fi
    api_put "drives/${id}" "$drive"
  done < <(jq -c '.api.drives[]' "$CONFIG")

  while IFS= read -r iface; do
    id="$(printf '%s' "$iface" | jq -r '.iface_id')"
    api_put "network-interfaces/${id}" \
      "$(printf '%s' "$iface" | jq -c --arg t "$TAP" '.host_dev_name=$t')"
  done < <(jq -c '.api["network-interfaces"][]' "$CONFIG")

  api_put "actions" '{"action_type":"InstanceStart"}'
}

wait_healthy() {
  local e=0
  while (( e < TIMEOUT )); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then return 0; fi
    sleep 1; e=$((e+1))
  done
  echo "Health check timed out after ${TIMEOUT}s: $HEALTH_URL" >&2
  return 1
}

write_metrics() {
  local pid uid seccomp cgdir cpu_max mem_max pids_max
  pid="$(fc_pid)"
  uid="$(sudo awk '/^Uid:/{print $2}' "/proc/${pid}/status" 2>/dev/null || true)"
  seccomp="$(sudo awk '/^Seccomp:/{print $2}' "/proc/${pid}/status" 2>/dev/null || true)"
  cgdir="/sys/fs/cgroup/firecracker/${APP}"
  cpu_max="$(cat "$cgdir/cpu.max" 2>/dev/null || true)"
  mem_max="$(cat "$cgdir/memory.max" 2>/dev/null || true)"
  pids_max="$(cat "$cgdir/pids.max" 2>/dev/null || true)"
  jq -n \
    --arg app "$APP" \
    --arg mode "jailed" \
    --arg started_at "$STARTED_AT" \
    --arg health_url "$HEALTH_URL" \
    --arg jail_root "$JAIL_ROOT" \
    --arg cpu_max "$cpu_max" \
    --arg mem_max "$mem_max" \
    --arg pids_max "$pids_max" \
    --argjson boot_ms "$BOOT_MS" \
    --argjson pid "${pid:-0}" \
    --argjson uid "${uid:-0}" \
    --argjson seccomp "${seccomp:-0}" \
    --argjson vcpu "$(cfg '.api["machine-config"].vcpu_count')" \
    --argjson mem_mib "$(cfg '.api["machine-config"].mem_size_mib')" \
    '{
      application: $app,
      mode: $mode,
      started_at: $started_at,
      boot_ms: $boot_ms,
      health_url: $health_url,
      healthy: true,
      pid: $pid,
      uid: $uid,
      seccomp: $seccomp,
      chroot: true,
      jail_root: $jail_root,
      vcpu_count: $vcpu,
      mem_size_mib: $mem_mib,
      cgroups: {cpu_max: $cpu_max, memory_max: $mem_max, pids_max: $pids_max}
    }' >"$METRICS_FILE"
}

do_up() {
  require_cmd firecracker; require_cmd jailer; require_cmd curl
  require_cmd ip; require_cmd nft; require_cmd jq
  [[ -f "$ROOT_DIR/images/kernel/vmlinux" ]] || { echo "Kernel missing (run setup-host.sh)" >&2; exit 1; }
  [[ -f "$ROOT_DIR/images/rootfs/${APP}.ext4" ]] || { echo "Rootfs missing (run build-rootfs.sh)" >&2; exit 1; }
  [[ -f "$ROOT_DIR/images/data/${APP}-data.ext4" ]] || { echo "Data image missing" >&2; exit 1; }

  sudo -v
  do_down >/dev/null 2>&1 || true

  STARTED_AT="$(iso_now)"
  local start_ms; start_ms="$(now_ms)"

  prepare_cgroups
  "$NET_SCRIPT" "$APP" up
  prepare_jail
  start_jailer

  if ! wait_socket; then
    echo "API socket not created. jailer output:" >&2
    cat "$JAILER_LOG" >&2 || true
    do_down; exit 1
  fi

  echo "== Configuring VM via jailed API =="
  configure_api

  echo "== Waiting for health =="
  if ! wait_healthy; then
    echo "--- jailer.out ---" >&2; cat "$JAILER_LOG" >&2 || true
    echo "--- firecracker.log (inside jail) ---" >&2; sudo cat "$JAIL_ROOT/firecracker.log" >&2 || true
    do_down; exit 1
  fi

  BOOT_MS=$(( $(now_ms) - start_ms ))
  write_metrics
  echo "${APP} (jailed) is up (${HEALTH_URL})"
}

if [[ "$ACTION" == "down" ]]; then do_down; exit 0; fi
do_up
