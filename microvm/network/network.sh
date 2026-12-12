#!/usr/bin/env bash
set -euo pipefail

usage() { echo "Usage: $(basename "$0") <application> <up|down> [basic]" >&2; exit 1; }
[[ $# -ge 2 && $# -le 3 ]] || usage
APP="$1"; ACTION="${2}"; MODE="${3:-filtered}"
case "$ACTION" in up|down) ;; *) echo "Unknown action: $ACTION" >&2; exit 1 ;; esac
case "$MODE" in filtered|basic) ;; *) echo "Unknown mode: $MODE" >&2; exit 1 ;; esac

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
TABLE="microvm_${NET_OCTET}"

network_down() {
  sudo ip link del "$TAP" 2>/dev/null || true
  sudo nft delete table inet "$TABLE" 2>/dev/null || true
}

network_up() {
  require_cmd ip; require_cmd nft
  network_down
  echo "== Creating network ($TAP ${HOST_CIDR}) =="
  sudo ip tuntap add dev "$TAP" mode tap
  sudo ip addr add "${HOST_CIDR}" dev "$TAP"
  sudo ip link set "$TAP" up
  sudo sysctl -w net.ipv4.ip_forward=1 >/dev/null
  sudo sysctl -w net.ipv4.conf.all.route_localnet=1 >/dev/null

  if [[ "$MODE" == "basic" ]]; then
    sudo nft -f - <<NFT
add table inet ${TABLE}
delete table inet ${TABLE}
add table inet ${TABLE}
add chain inet ${TABLE} prerouting { type nat hook prerouting priority -100; }
add rule inet ${TABLE} prerouting iifname "lo" ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet ${TABLE} output { type nat hook output priority -100; }
add rule inet ${TABLE} output ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet ${TABLE} postrouting { type nat hook postrouting priority 100; }
add rule inet ${TABLE} postrouting oifname "$TAP" ip daddr ${GUEST_IP} tcp dport ${PORT} snat ip to ${HOST_IP}
add rule inet ${TABLE} postrouting oifname != "lo" ip saddr ${GUEST_IP} masquerade
NFT
  else
    sudo nft -f - <<NFT
add table inet ${TABLE}
delete table inet ${TABLE}
add table inet ${TABLE}
add chain inet ${TABLE} forward { type filter hook forward priority 0; policy drop; }
add rule inet ${TABLE} forward iifname "$TAP" oifname != "$TAP" ip daddr 172.16.0.0/12 drop
add rule inet ${TABLE} forward iifname "$TAP" oifname "$TAP" drop
add rule inet ${TABLE} forward iifname "$TAP" oifname != "lo" accept
add rule inet ${TABLE} forward oifname "$TAP" ct state established,related accept
add chain inet ${TABLE} input { type filter hook input priority 0; policy accept; }
add rule inet ${TABLE} input iifname "$TAP" ct state established,related accept
add rule inet ${TABLE} input iifname "$TAP" drop
add chain inet ${TABLE} prerouting { type nat hook prerouting priority -100; }
add rule inet ${TABLE} prerouting iifname "lo" ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet ${TABLE} output { type nat hook output priority -100; }
add rule inet ${TABLE} output ip daddr 127.0.0.1 tcp dport ${PORT} dnat ip to ${GUEST_IP}:${PORT}
add chain inet ${TABLE} postrouting { type nat hook postrouting priority 100; }
add rule inet ${TABLE} postrouting oifname "$TAP" ip daddr ${GUEST_IP} tcp dport ${PORT} snat ip to ${HOST_IP}
add rule inet ${TABLE} postrouting oifname != "lo" ip saddr ${GUEST_IP} masquerade
NFT
  fi
}

if [[ "$ACTION" == "up" ]]; then
  network_up
else
  network_down
  echo "Network for ${APP} removed."
fi
