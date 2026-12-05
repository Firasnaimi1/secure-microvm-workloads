#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS=(citizen-registry-api document-vault reporting-service)

usage() {
  echo "Usage: $(basename "$0") [app-name|all]" >&2
  exit 1
}

build_one() {
  local app="$1"
  local dir="$SCRIPT_DIR/$app"
  if [[ ! -d "$dir" || ! -f "$dir/Dockerfile" ]]; then
    echo "Unknown app or missing Dockerfile: $app" >&2
    exit 1
  fi
  echo "==> Building lab/$app"
  docker build -t "lab/$app" "$dir"
}

target="${1:-all}"
if [[ "$target" == "all" ]]; then
  for app in "${APPS[@]}"; do
    build_one "$app"
  done
elif [[ "$target" == "-h" || "$target" == "--help" ]]; then
  usage
else
  build_one "$target"
fi

echo "Build complete."