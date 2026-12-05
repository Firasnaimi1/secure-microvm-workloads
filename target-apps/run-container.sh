#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  echo "Usage: $(basename "$0") <application> <default|hardened|misconfig> <up|down>" >&2
  exit 1
}

[[ $# -eq 3 ]] || usage

APP="$1"
MODE="$2"
ACTION="$3"

case "$APP" in
  citizen-registry-api) PORT=8001 ;;
  document-vault)       PORT=8002 ;;
  reporting-service)    PORT=8003 ;;
  *) echo "Unknown application: $APP" >&2; exit 1 ;;
esac

case "$MODE" in
  default|hardened|misconfig) ;;
  *) echo "Unknown mode: $MODE" >&2; exit 1 ;;
esac

case "$ACTION" in
  up|down) ;;
  *) echo "Unknown action: $ACTION" >&2; exit 1 ;;
esac

IMAGE="lab/$APP"
CONTAINER="lab-${APP}-${MODE}"
NET="lab-net-${APP}"
DATA_VOL="lab-data-${APP}-${MODE}"
HOST_PORT="$PORT"
HEALTH_URL="http://127.0.0.1:${HOST_PORT}/health"
TIMEOUT=60

cleanup_container() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
}

cleanup_network() {
  docker network rm "$NET" >/dev/null 2>&1 || true
}

wait_healthy() {
  local elapsed=0
  while (( elapsed < TIMEOUT )); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done
  echo "Health check timed out after ${TIMEOUT}s: $HEALTH_URL" >&2
  docker logs --tail 50 "$CONTAINER" >&2 || true
  return 1
}

do_down() {
  cleanup_container
  cleanup_network
  docker volume rm "$DATA_VOL" >/dev/null 2>&1 || true
}

do_up() {
  command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 1; }
  command -v curl >/dev/null 2>&1 || { echo "curl not found" >&2; exit 1; }
  docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "Image not found: $IMAGE (run build-all.sh)" >&2; exit 1; }

  # Clean previous instance for a fresh state.
  cleanup_container

  local args=(
    docker run -d
    --name "$CONTAINER"
    --label "lab.app=$APP"
    --label "lab.mode=$MODE"
    -p "127.0.0.1:${HOST_PORT}:${PORT}"
    -e "PORT=${PORT}"
    -e "ENABLE_VULN=${ENABLE_VULN:-0}"
    -v "${DATA_VOL}:/data"
  )

  case "$MODE" in
    default)
      # Default container settings; run as root to match the baseline.
      args+=(--user 0:0)
      ;;
    hardened)
      docker network inspect "$NET" >/dev/null 2>&1 || docker network create "$NET" >/dev/null
      args+=(
        --network "$NET"
        --user 10001:10001
        --read-only
        --cap-drop ALL
        --security-opt no-new-privileges:true
        --pids-limit 128
        --memory 256m
        --cpus 1.0
        --tmpfs /tmp:rw,noexec,nosuid,size=64m
      )
      ;;
    misconfig)
      # Intentional misconfiguration for positive-control tests.
      args+=(
        --user 0:0
        --privileged
        -v /var/run/docker.sock:/var/run/docker.sock
      )
      ;;
  esac

  args+=("$IMAGE")

  MSYS_NO_PATHCONV=1 "${args[@]}" >/dev/null

  if ! wait_healthy; then
    cleanup_container
    exit 1
  fi

  echo "${CONTAINER} is up (${HEALTH_URL})"
}

if [[ "$ACTION" == "down" ]]; then
  do_down
  exit 0
fi

do_up