#!/usr/bin/env bash
set -euo pipefail

fail() { echo "[FAIL] $1" >&2; exit 1; }
ok() { echo "[OK] $1"; }
warn() { echo "[WARN] $1" >&2; }

echo "== Host check (Firecracker/KVM) =="

kver="$(uname -r)"
ok "Kernel: $kver"

if grep -Eq '(vmx|svm)' /proc/cpuinfo; then
  ok "CPU virtualization flag present"
else
  warn "CPU virtualization flag not visible (may still work with nested virt)"
fi

[[ -e /dev/kvm ]] || fail "/dev/kvm missing (enable KVM / nested virtualization)"
ok "/dev/kvm exists"

if [[ -r /dev/kvm && -w /dev/kvm ]]; then
  ok "/dev/kvm is readable/writable"
else
  warn "/dev/kvm not rw for current user; use sudo or add user to kvm group"
fi

if lsmod 2>/dev/null | grep -Eq '^kvm(_intel|_amd)?'; then
  ok "KVM kernel module loaded"
else
  warn "KVM module not listed by lsmod (WSL may still expose /dev/kvm)"
fi

missing=0
for cmd in curl ip python3 dd mkfs.ext4 mount umount; do
  if command -v "$cmd" >/dev/null 2>&1; then ok "tool: $cmd"; else echo "[MISS] tool: $cmd" >&2; missing=1; fi
done
for cmd in nft jq docker firecracker jailer; do
  if command -v "$cmd" >/dev/null 2>&1; then ok "tool: $cmd"; else warn "missing: $cmd"; fi
done

[[ "$missing" -eq 0 ]] || fail "Missing required tools."
echo "Host check passed."
