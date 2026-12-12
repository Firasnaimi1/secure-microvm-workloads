#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $(basename "$0") <up|down|status>" >&2
  exit 1
}

[[ $# -eq 1 ]] || usage
ACTION="$1"
case "$ACTION" in
  up|down|status) ;;
  *) usage ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICES_PY="$SCRIPT_DIR/lab_services.py"

LAB_DIR="${LAB_DIR:-/opt/lab}"
HOST_CANARY="$LAB_DIR/host_canary.txt"
SERVICE_CANARY="$LAB_DIR/host_service_canary.txt"
ESCAPE_PROOF="$LAB_DIR/escape_proof.txt"
COLLECTOR_LOG="$LAB_DIR/collector.log"
SERVICE_LOG="$LAB_DIR/services.log"
PID_FILE="$LAB_DIR/services.pid"

SERVICE_PORT="${SERVICE_PORT:-9000}"
COLLECTOR_PORT="${COLLECTOR_PORT:-9100}"

HOST_CANARY_CONTENT="CANARY{host}:9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"
SERVICE_CANARY_CONTENT="CANARY{host-service}:f47ac10b-58cc-4372-a567-0e02b2c3d479"

SUDO=""
need_sudo() {
  if mkdir -p "$LAB_DIR" 2>/dev/null && [ -w "$LAB_DIR" ]; then
    SUDO=""
    return 0
  fi
  command -v sudo >/dev/null 2>&1 || { echo "sudo is required to manage $LAB_DIR" >&2; exit 1; }
  if sudo -n true 2>/dev/null; then
    SUDO="sudo"
    return 0
  fi
  echo "Cannot write $LAB_DIR and passwordless sudo is unavailable. Set LAB_DIR to a writable path." >&2
  exit 1
}

require_tools() {
  command -v python3 >/dev/null 2>&1 || { echo "python3 not found" >&2; exit 1; }
  command -v curl >/dev/null 2>&1 || { echo "curl not found" >&2; exit 1; }
}

stop_services() {
  local quiet="${1:-}"
  if $SUDO test -s "$PID_FILE"; then
    local pid
    pid="$($SUDO cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "${pid:-}" ]]; then
      $SUDO kill "$pid" 2>/dev/null || true
      sleep 0.3
      $SUDO kill -9 "$pid" 2>/dev/null || true
    fi
    $SUDO rm -f "$PID_FILE"
  fi
  $SUDO pkill -f "lab_services.py" 2>/dev/null || true
  if [[ -z "$quiet" ]]; then
    echo "Canary services stopped."
  fi
}

start_services() {
  $SUDO mkdir -p "$LAB_DIR"
  $SUDO chmod 0755 "$LAB_DIR"
  printf '%s\n' "$HOST_CANARY_CONTENT" | $SUDO tee "$HOST_CANARY" >/dev/null
  printf '%s\n' "$SERVICE_CANARY_CONTENT" | $SUDO tee "$SERVICE_CANARY" >/dev/null
  $SUDO chmod 0644 "$HOST_CANARY" "$SERVICE_CANARY"
  $SUDO rm -f "$ESCAPE_PROOF"

  stop_services quiet
  $SUDO rm -f "$PID_FILE"

  $SUDO sh -c "cd '$LAB_DIR' && : > '$COLLECTOR_LOG' && nohup python3 '$SERVICES_PY' \
    --service-port '$SERVICE_PORT' --collector-port '$COLLECTOR_PORT' \
    --service-canary '$SERVICE_CANARY' --collector-log '$COLLECTOR_LOG' \
    --pid-file '$PID_FILE' >> '$SERVICE_LOG' 2>&1 &"

  local i
  for i in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${SERVICE_PORT}/" >/dev/null 2>&1 \
      && curl -fsS "http://127.0.0.1:${COLLECTOR_PORT}/" >/dev/null 2>&1; then
      echo "Canary services up (service ${SERVICE_PORT}, collector ${COLLECTOR_PORT})."
      echo "Host canary:    ${HOST_CANARY}"
      echo "Service canary: ${SERVICE_CANARY}"
      echo "Collector log:  ${COLLECTOR_LOG}"
      return 0
    fi
    sleep 0.5
  done

  echo "Canary services failed to start; see $SERVICE_LOG" >&2
  $SUDO tail -n 50 "$SERVICE_LOG" >&2 || true
  return 1
}

show_status() {
  local status=0
  if $SUDO test -f "$HOST_CANARY"; then
    echo "host canary:    present ($HOST_CANARY)"
  else
    echo "host canary:    missing ($HOST_CANARY)"
    status=1
  fi
  if $SUDO test -f "$SERVICE_CANARY"; then
    echo "service canary: present ($SERVICE_CANARY)"
  else
    echo "service canary: missing ($SERVICE_CANARY)"
    status=1
  fi
  if curl -fsS "http://127.0.0.1:${SERVICE_PORT}/" >/dev/null 2>&1; then
    echo "service port:   up (${SERVICE_PORT})"
  else
    echo "service port:   down (${SERVICE_PORT})"
    status=1
  fi
  if curl -fsS "http://127.0.0.1:${COLLECTOR_PORT}/" >/dev/null 2>&1; then
    echo "collector port: up (${COLLECTOR_PORT})"
  else
    echo "collector port: down (${COLLECTOR_PORT})"
    status=1
  fi
  return "$status"
}

need_sudo

case "$ACTION" in
  up)
    require_tools
    start_services
    ;;
  down)
    stop_services
    $SUDO rm -f "$ESCAPE_PROOF"
    ;;
  status)
    show_status
    ;;
esac
