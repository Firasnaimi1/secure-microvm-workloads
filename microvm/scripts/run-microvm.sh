#!/usr/bin/env bash
set -euo pipefail

usage() { echo "Usage: $(basename "$0") <application> <up|down>" >&2; exit 1; }
[[ $# -eq 2 ]] || usage
APP="$1"; ACTION="$2"

case "$APP" in
  citizen-registry-api) PORT=8001; NET_OCTET=1 ;;
  document-vault)       PORT=8002; NET_OCTET=2 ;;
  reporting-service)    PORT=8003; NET_OCTET=3 ;;
  *) echo "Unknown application: $APP" >&2; exit 1 ;;
esac
case "$ACTION" in up|down) ;; *) echo "Unknown action: $ACTION" >&2; exit 1 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
KERNEL="$ROOT_DIR/images/kernel/vmlinux"
ROOTFS="$ROOT_DIR/images/rootfs/${APP}.ext4"
DATA_IMG="$ROOT_DIR/images/data/${APP}-data.ext4"
RUNTIME_BASE="${MICROVM_RUNTIME_DIR:-/tmp/microvm}"
LOG_DIR="$ROOT_DIR/logs/$APP"; SOCK_DIR="$RUNTIME_BASE/sockets"; RUN_DIR="$RUNTIME_BASE/run"
mkdir -p "$LOG_DIR" "$SOCK_DIR" "$RUN_DIR"

TAP="tap-${NET_OCTET}"; HOST_IP="172.16.${NET_OCTET}.1"; GUEST_IP="172.16.${NET_OCTET}.2"
API_SOCK="$SOCK_DIR/${APP}.sock"; PID_FILE="$RUN_DIR/${APP}.pid"; LOG_FILE="$LOG_DIR/firecracker.log"
HEALTH_URL="http://127.0.0.1:${PORT}/health"; TIMEOUT=60

require_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "Missing command: $1" >&2; exit 1; }; }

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
  [[ -f "$KERNEL" ]] || { echo "Kernel not found: $KERNEL (run setup-host.sh)" >&2; exit 1; }
  [[ -f "$ROOTFS" ]] || { echo "Rootfs not found: $ROOTFS (run build-rootfs.sh $APP)" >&2; exit 1; }
  [[ -f "$DATA_IMG" ]] || { echo "Data image not found: $DATA_IMG (run build-rootfs.sh $APP)" >&2; exit 1; }

  do_down >/dev/null 2>&1 || true

  echo "== Creating network ($TAP 172.16.${NET_OCTET}.0/30) =="
  sudo ip tuntap add dev "$TAP" mode tap
  sudo ip addr add "${HOST_IP}/30" dev "$TAP"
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

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/boot-source' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$(jq -n --arg k "$KERNEL" --arg ba "console=ttyS0 reboot=k panic=1 pci=off init=/sbin/app-init" '{kernel_image_path:$k, boot_args:$ba}')" >/dev/null

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/drives/rootfs' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$(jq -n --arg p "$ROOTFS" '{drive_id:"rootfs", path_on_host:$p, is_root_device:true, is_read_only:true}')" >/dev/null

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/drives/data' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$(jq -n --arg p "$DATA_IMG" '{drive_id:"data", path_on_host:$p, is_root_device:false, is_read_only:false}')" >/dev/null

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/network-interfaces/eth0' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d "$(jq -n --arg iface "$TAP" --arg mac "AA:FC:00:00:00:0${NET_OCTET}" '{iface_id:"eth0", guest_mac:$mac, host_dev_name:$iface}')" >/dev/null

  curl --unix-socket "$API_SOCK" -fsS -X PUT 'http://localhost/machine-config' \
    -H 'Accept: application/json' -H 'Content-Type: application/json' \
    -d '{"vcpu_count":2,"mem_size_mib":512,"smt":false}' >/dev/null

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
