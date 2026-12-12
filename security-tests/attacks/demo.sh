#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
PYTHON="${PYTHON:-python3}"

usage() {
  echo "Usage: $(basename "$0") [attack-id] [application]" >&2
  echo "Default: NET-03 against citizen-registry-api" >&2
  exit 1
}

ATTACK_ID="${1:-NET-03}"
APP="${2:-citizen-registry-api}"
APPS=(citizen-registry-api document-vault reporting-service)

case " ${APPS[*]} " in
  *" $APP "*) ;;
  *) echo "Unknown application: $APP" >&2; usage ;;
esac

[[ -f "$SCRIPT_DIR/run_attack.py" ]] || { echo "run_attack.py not found" >&2; exit 1; }
command -v "$PYTHON" >/dev/null 2>&1 || { echo "$PYTHON not found" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 1; }

export ENABLE_VULN=1

cleanup() {
  local app
  for app in "${APPS[@]}"; do
    bash "$ROOT_DIR/target-apps/run-container.sh" "$app" default down >/dev/null 2>&1 || true
    bash "$ROOT_DIR/microvm/scripts/run-microvm-jailed.sh" "$app" down >/dev/null 2>&1 || true
  done
  bash "$SCRIPT_DIR/setup_canaries.sh" down >/dev/null 2>&1 || true
}
trap cleanup EXIT

run_attack() {
  local env_name="$1"
  "$PYTHON" "$SCRIPT_DIR/run_attack.py" --env "$env_name" --app "$APP" --test "$ATTACK_ID" \
    || echo "attack ${ATTACK_ID} reported an execution problem" >&2
}

bash "$SCRIPT_DIR/setup_canaries.sh" up

echo "=== container-default: ${ATTACK_ID} on ${APP} ==="
for app in "${APPS[@]}"; do
  bash "$ROOT_DIR/target-apps/run-container.sh" "$app" default up
done
run_attack container-default
for app in "${APPS[@]}"; do
  bash "$ROOT_DIR/target-apps/run-container.sh" "$app" default down
done

echo "=== microvm: ${ATTACK_ID} on ${APP} ==="
for app in "${APPS[@]}"; do
  bash "$ROOT_DIR/microvm/scripts/run-microvm-jailed.sh" "$app" up
done
run_attack microvm
for app in "${APPS[@]}"; do
  bash "$ROOT_DIR/microvm/scripts/run-microvm-jailed.sh" "$app" down
done

echo "Results: ${ROOT_DIR}/security-tests/results"
