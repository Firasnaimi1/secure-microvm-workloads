#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
PYTHON="${PYTHON:-python3}"

usage() {
  echo "Usage: $(basename "$0") [--env <name>] [--apps <a,b,c>] [--repeats <n>]" >&2
  echo "Runs the resource-impact tests repeatedly and keeps per-run JSON records." >&2
  exit 1
}

ENV_NAME="container-default"
APPS_CSV="citizen-registry-api,document-vault,reporting-service"
REPEATS=3

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env) ENV_NAME="$2"; shift 2 ;;
    --apps) APPS_CSV="$2"; shift 2 ;;
    --repeats) REPEATS="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

IFS=',' read -r -a APPS <<< "$APPS_CSV"
[[ ${#APPS[@]} -gt 0 ]] || usage

command -v "$PYTHON" >/dev/null 2>&1 || { echo "$PYTHON not found" >&2; exit 1; }

echo "== Resource stability campaign =="
echo "environment=$ENV_NAME repeats=$REPEATS apps=${APPS[*]}"

for app in "${APPS[@]}"; do
  app="$(echo "$app" | xargs)"
  [[ -n "$app" ]] || continue
  echo ""
  echo "-- $app --"
  "$PYTHON" "$SCRIPT_DIR/run_attack.py" --env "$ENV_NAME" --app "$app" --category RES --repeat "$REPEATS"
done

echo ""
echo "Per-run records: security-tests/results/$ENV_NAME/<app>/RES-XX.runN.json"
echo "Aggregated records: security-tests/results/$ENV_NAME/<app>/RES-XX.json"
