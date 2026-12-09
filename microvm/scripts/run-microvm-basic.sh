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
VULN_ENABLED=false
if [[ "${ENABLE_VULN:-0}" == "1" || "$(cfg '.runtime.enable_vuln // false')" == "true" ]]; then
  VULN_ENABLED=true
fi

RUNTIME_BASE="${MICROVM_RUNTIME_DIR:-/tmp/microvm}"
LOG_DIR="$ROOT_DIR/logs/$APP"; SOCK_DIR="$RUNTIME_BASE/sockets"; RUN_DIR="$RUNTIME_BASE/run"
mkdir -p "$LOG_DIR" "$SOCK_DIR" "$RUN_DIR"

API_SOCK="$SOCK_DIR/${APP}-basic.sock"; PID_FILE="$RUN_DIR/${APP}-basic.pid"; LOG_FILE="$LOG_DIR/firecracker-basic.log"
METRICS_FILE="$LOG_DIR/metrics-basic.json"
HEALTH_URL="http://127.0.0.1:${PORT}/health"; TIMEOUT=60

RESOLVED="$(sed "s|@ROOT@|$ROOT_DIR|g" "$CONFIG")"

api_put() {
  local endpoint="$1" filter="$2"
  curl --unix-socket "$API_SOCK" -fsS -X PUT "http://localhost/${endpoint}" \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$(printf '%s' "$RESOLVED" | jq -c "$filter")" >/dev/null
}

check_images() {
  local p
  while IFS= read -r p; do
    [[ -f "$p" ]] || { echo "Image not found: $p (run setup-host.sh / build-rootfs.sh)" >&2; exit 1; }
  done < <(printf '%s' "$RESOLVED" | jq -r '.api["boot-source"].kernel_image_path, (.api.drives[].path_on_host)')
}

stop_fc() {
  if [[ -f "$PID_FILE" ]]; then
    local pid; pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "${pid}" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      sleep 1
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
  fi
  rm -f "$API_SOCK"
}

do_down() {
  stop_fc
  "$NET_SCRIPT" "$APP" down >/dev/null 2>&1 || true
  echo "${APP} (basic) stopped."
}

wait_healthy() {
  local e=0
  while (( e < TIMEOUT )); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then return 0; fi
    sleep 1; e=$((e+1))
  done
  echo "Health check timed out after ${TIMEOUT}s: $HEALTH_URL" >&2
  tail -n 50 "$LOG_FILE" >&2 || true
  return 1
}

write_metrics() {
  local pid uid seccomp
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  uid="$(awk '/^Uid:/{print $2}' "/proc/${pid}/status" 2>/dev/null || true)"
  seccomp="$(awk '/^Seccomp:/{print $2}' "/proc/${pid}/status" 2>/dev/null || true)"
  jq -n \
    --arg app "$APP" \
    --arg mode "basic" \
    --arg started_at "$STARTED_AT" \
    --arg health_url "$HEALTH_URL" \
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
      vcpu_count: $vcpu,
      mem_size_mib: $mem_mib
    }' >"$METRICS_FILE"
}

do_up() {
  require_cmd firecracker; require_cmd curl; require_cmd ip; require_cmd nft; require_cmd jq
  check_images

  sudo -v
  do_down >/dev/null 2>&1 || true

  STARTED_AT="$(iso_now)"
  local start_ms; start_ms="$(now_ms)"

  "$NET_SCRIPT" "$APP" up basic

  echo "== Starting Firecracker (basic) =="
  rm -f "$API_SOCK" "$LOG_FILE"; touch "$LOG_FILE"
  firecracker --api-sock "$API_SOCK" --log-path "$LOG_FILE" --level Info --show-level --show-log-origin >"$LOG_DIR/firecracker-basic.stdout.log" 2>&1 &
  echo $! > "$PID_FILE"; sleep 0.2

  local boot_filter='.api["boot-source"]'
  if [[ "$VULN_ENABLED" == "true" ]]; then
    boot_filter='.api["boot-source"] | .boot_args += " LAB_VULN=1"'
  fi
  api_put "boot-source" "$boot_filter"
  api_put "machine-config" '.api["machine-config"]'

  local drive id iface
  while IFS= read -r drive; do
    id="$(printf '%s' "$drive" | jq -r '.drive_id')"
    api_put "drives/${id}" ".api.drives[] | select(.drive_id == \"${id}\") | del(.rate_limiter)"
  done < <(printf '%s' "$RESOLVED" | jq -c '.api.drives[]')

  while IFS= read -r iface; do
    id="$(printf '%s' "$iface" | jq -r '.iface_id')"
    api_put "network-interfaces/${id}" ".api[\"network-interfaces\"][] | select(.iface_id == \"${id}\") | del(.rx_rate_limiter, .tx_rate_limiter)"
  done < <(printf '%s' "$RESOLVED" | jq -c '.api["network-interfaces"][]')

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/actions' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d '{"action_type":"InstanceStart"}' >/dev/null

  echo "== Waiting for health =="
  if ! wait_healthy; then
    echo "--- firecracker stdout ---" >&2
    tail -n 80 "$LOG_DIR/firecracker-basic.stdout.log" >&2 || true
    do_down
    exit 1
  fi

  BOOT_MS=$(( $(now_ms) - start_ms ))
  write_metrics
  echo "${APP} (basic) is up (${HEALTH_URL})"
}

if [[ "$ACTION" == "down" ]]; then do_down; exit 0; fi
do_up
