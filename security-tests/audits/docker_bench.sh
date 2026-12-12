#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESULTS_DIR="$SCRIPT_DIR/results"
mkdir -p "$RESULTS_DIR"

usage() {
  echo "Usage: $(basename "$0")" >&2
  exit 1
}

[[ $# -eq 0 ]] || usage
command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 1; }

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$RESULTS_DIR/docker-bench-${STAMP}.txt"

if ! docker image inspect docker/docker-bench-security >/dev/null 2>&1; then
  echo "Pulling docker/docker-bench-security..."
  docker pull docker/docker-bench-security >/dev/null
fi

cmd=(
  docker run --rm
  --net host
  --pid host
  --userns host
  --cap-add audit_control
  -e "DOCKER_CONTENT_TRUST=${DOCKER_CONTENT_TRUST:-0}"
  -e "DOCKER_API_VERSION=${DOCKER_API_VERSION:-1.40}"
  -v /etc:/etc:ro
  -v /var/lib:/var/lib:ro
  -v /var/run/docker.sock:/var/run/docker.sock:ro
  --label docker_bench_security
)

for path in /usr/bin/containerd /usr/bin/runc /usr/lib/systemd; do
  if [[ -e "$path" ]]; then
    cmd+=(-v "$path:$path:ro")
  fi
done

cmd+=(docker/docker-bench-security)

echo "Running Docker Bench for Security..."
"${cmd[@]}" 2>&1 | tee "$OUT" || true

echo
echo "Report: $OUT"
