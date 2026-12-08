#!/usr/bin/env bash
set -euo pipefail

usage() { echo "Usage: $(basename "$0") <application>" >&2; exit 1; }
[[ $# -eq 1 ]] || usage
APP="$1"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG="$ROOT_DIR/config/${APP}.json"
[[ -f "$CONFIG" ]] || { echo "Config not found: $CONFIG" >&2; exit 1; }

require_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "Missing command: $1" >&2; exit 1; }; }
require_cmd jq

cfg() { jq -r "$1" "$CONFIG"; }

UID_EXP="$(cfg '.hardening.uid')"
CHROOT_BASE="$(cfg '.hardening.chroot_base')"
JAIL_ROOT="${CHROOT_BASE}/firecracker/${APP}/root"
PID_FILE_HOST="${JAIL_ROOT}/firecracker.pid"
CGDIR="/sys/fs/cgroup/firecracker/${APP}"

fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails+1)); }

PID="$(sudo cat "$PID_FILE_HOST" 2>/dev/null || true)"
if [[ -z "$PID" ]]; then
  echo "FAIL  no running VM found for ${APP} (${PID_FILE_HOST})"
  exit 1
fi
echo "== Hardening report: ${APP} (pid ${PID}) =="

UID_ACT="$(sudo awk '/^Uid:/{print $2}' "/proc/${PID}/status" 2>/dev/null || true)"
[[ "$UID_ACT" == "$UID_EXP" ]] && pass "process runs as uid ${UID_EXP}" || fail "uid is ${UID_ACT:-unknown}, expected ${UID_EXP}"

CAP="$(sudo awk '/^CapEff:/{print $2}' "/proc/${PID}/status" 2>/dev/null || true)"
[[ "$CAP" == "0000000000000000" ]] && pass "no effective capabilities" || fail "CapEff=${CAP:-unknown}"

SEC="$(sudo awk '/^Seccomp:/{print $2}' "/proc/${PID}/status" 2>/dev/null || true)"
[[ "$SEC" == "2" ]] && pass "seccomp filter active (mode 2)" || fail "seccomp mode ${SEC:-unknown} (guest may still be booting)"

ROOT_INO="$(sudo stat -Lc '%i' "/proc/${PID}/root" 2>/dev/null || true)"
HOST_INO="$(sudo stat -c '%i' / 2>/dev/null || true)"
[[ -n "$ROOT_INO" && "$ROOT_INO" != "$HOST_INO" ]] && pass "root is confined to the jail (inode ${ROOT_INO})" || fail "jail root inode (${ROOT_INO:-unknown}) matches host root (${HOST_INO:-unknown})"

for f in kernel rootfs.ext4 data.ext4; do
  sudo test -e "${JAIL_ROOT}/${f}" && pass "jail contains ${f}" || fail "jail missing ${f}"
done

MNT_ACT="$(sudo readlink "/proc/${PID}/ns/mnt" 2>/dev/null || true)"
MNT_HOST="$(sudo readlink "/proc/1/ns/mnt" 2>/dev/null || true)"
[[ -n "$MNT_ACT" && "$MNT_ACT" != "$MNT_HOST" ]] && pass "dedicated mount namespace" || fail "mount namespace shared with host"

PIDNS_ACT="$(sudo readlink "/proc/${PID}/ns/pid" 2>/dev/null || true)"
PIDNS_HOST="$(sudo readlink "/proc/1/ns/pid" 2>/dev/null || true)"
[[ -n "$PIDNS_ACT" && "$PIDNS_ACT" != "$PIDNS_HOST" ]] && pass "dedicated PID namespace" || fail "PID namespace shared with host"

CGROUP_ACT="$(sudo awk -F: '/^0::/{print $3}' "/proc/${PID}/cgroup" 2>/dev/null || true)"
[[ "$CGROUP_ACT" == *"/firecracker/${APP}"* ]] && pass "process attached to dedicated cgroup (${CGROUP_ACT})" || fail "cgroup is ${CGROUP_ACT:-unknown}"

check_limit() {
  local file="$1" expected="$2" actual
  actual="$(cat "${CGDIR}/${file}" 2>/dev/null || true)"
  [[ "$actual" == "$expected" ]] && pass "${file} = ${expected}" || fail "${file} = ${actual:-unset}, expected ${expected}"
}

check_limit "cpu.max" "$(cfg '.hardening.cgroups["cpu.max"]')"
check_limit "memory.max" "$(cfg '.hardening.cgroups["memory.max"]')"
check_limit "pids.max" "$(cfg '.hardening.cgroups["pids.max"]')"

echo "== ${fails} check(s) failed =="
[[ "$fails" -eq 0 ]]
