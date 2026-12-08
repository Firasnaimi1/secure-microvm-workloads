#!/usr/bin/env bash
set -euo pipefail

usage() { echo "Usage: $(basename "$0") <application> <up|down>" >&2; exit 1; }
[[ $# -eq 2 ]] || usage
APP="$1"; ACTION="$2"
case "$ACTION" in up|down) ;; *) echo "Unknown action: $ACTION" >&2; exit 1 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG="$ROOT_DIR/config/${APP}.json"
[[ -f "$CONFIG" ]] || { echo "Config not found: $CONFIG" >&2; exit 1; }

require_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "Missing command: $1" >&2; exit 1; }; }
require_cmd jq

cfg() { jq -r "$1" "$CONFIG"; }

PORT="$(cfg '.runtime.host_port')"
NET_OCTET="$(cfg '.runtime.net_octet')"
TAP="$(cfg '.runtime.tap')"
HOST_CIDR="$(cfg '.runtime.host_cidr')"
HOST_IP="${HOST_CIDR%/*}"
GUEST_IP="$(cfg '.runtime.guest_ip')"

RUNTIME_BASE="${MICROVM_RUNTIME_DIR:-/tmp/microvm}"
LOG_DIR="$ROOT_DIR/logs/$APP"; SOCK_DIR="$RUNTIME_BASE/sockets"; RUN_DIR="$RUNTIME_BASE/run"
mkdir -p "$LOG_DIR" "$SOCK_DIR" "$RUN_DIR"

API_SOCK="$SOCK_DIR/${APP}.sock"; PID_FILE="$RUN_DIR/${APP}.pid"; LOG_FILE="$LOG_DIR/firecracker.log"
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

cleanup_net() {
  sudo ip link del "$TAP" 2>/dev/null || true
  sudo nft delete table inet "microvm_${NET_OCTET}" 2>/dev/null || true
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

do_down() { stop_fc; cleanup_net; echo "${APP} stopped."; }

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

do_up() {
  require_cmd firecracker; require_cmd curl; require_cmd ip; require_cmd nft; require_cmd jq
  check_images

  do_down >/dev/null 2>&1 || true

  echo "== Creating network ($TAP ${HOST_CIDR}) =="
  sudo ip tuntap add dev "$TAP" mode tap
  sudo ip addr add "${HOST_CIDR}" dev "$TAP"
  sudo ip link set "$TAP" up
  sudo sysctl -w net.ipv4.ip_forward=1 >/dev/null
  sudo sysctl -w net.ipv4.conf.all.route_localnet=1 >/dev/null

  sudo nft -f - <<NFT
add table inet microvm_${NET_OCTET}
delete table inet microvm_${NET_OCTET}
add table inet microvm_${NET_OCTET}
add chain inet microvm_${NET_OCTET} forward { type filter hook forward priority 0; policy drop; }
add rule inet microvm_${NET_OCTET} forward iifname "$TAP" oifname != "$TAP" ip daddr 172.16.0.0/12 drop
add rule inet microvm_${NET_OCTET} forward iifname "$TAP" oifname "$TAP" drop
add rule inet microvm_${NET_OCTET} forward iifname "$TAP" oifname != "lo" accept
add rule inet microvm_${NET_OCTET} forward oifname "$TAP" ct state established,related accept
add chain inet microvm_${NET_OCTET} prerouting { type nat hook prerouting priority -100; }
add rule inet microvm_${NET_OCTET} prerouting iifname "lo" ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet microvm_${NET_OCTET} output { type nat hook output priority -100; }
add rule inet microvm_${NET_OCTET} output ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet microvm_${NET_OCTET} postrouting { type nat hook postrouting priority 100; }
add rule inet microvm_${NET_OCTET} postrouting oifname "$TAP" ip daddr ${GUEST_IP} tcp dport ${PORT} snat ip to ${HOST_IP}
add rule inet microvm_${NET_OCTET} postrouting oifname != "lo" ip saddr ${GUEST_IP} masquerade
NFT

  echo "== Starting Firecracker =="
  rm -f "$API_SOCK" "$LOG_FILE"; touch "$LOG_FILE"
  firecracker --api-sock "$API_SOCK" --log-path "$LOG_FILE" --level Info --show-level --show-log-origin >"$LOG_DIR/firecracker.stdout.log" 2>&1 &
  echo $! > "$PID_FILE"; sleep 0.2

  api_put "boot-source" '.api["boot-source"]'
  api_put "machine-config" '.api["machine-config"]'

  local drive id iface
  while IFS= read -r drive; do
    id="$(printf '%s' "$drive" | jq -r '.drive_id')"
    api_put "drives/${id}" ".api.drives[] | select(.drive_id == \"${id}\")"
  done < <(printf '%s' "$RESOLVED" | jq -c '.api.drives[]')

  while IFS= read -r iface; do
    id="$(printf '%s' "$iface" | jq -r '.iface_id')"
    api_put "network-interfaces/${id}" ".api[\"network-interfaces\"][] | select(.iface_id == \"${id}\")"
  done < <(printf '%s' "$RESOLVED" | jq -c '.api["network-interfaces"][]')

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/actions' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d '{"action_type":"InstanceStart"}' >/dev/null

  echo "== Waiting for health =="
  if ! wait_healthy; then
    echo "--- firecracker stdout ---" >&2
    tail -n 80 "$LOG_DIR/firecracker.stdout.log" >&2 || true
    do_down
    exit 1
  fi
  echo "${APP} is up (${HEALTH_URL})"
}

if [[ "$ACTION" == "down" ]]; then do_down; exit 0; fi
do_up
