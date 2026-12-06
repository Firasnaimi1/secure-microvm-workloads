#!/usr/bin/env bash
set -euo pipefail

# Reproducible host setup for Firecracker lab (run on Linux host/WSL).
FC_VERSION="${FC_VERSION:-1.10.1}"
ARCH="$(uname -m)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
BIN_DIR="${BIN_DIR:-/usr/local/bin}"
IMAGES_DIR="$ROOT_DIR/images"
KERNEL_DIR="$IMAGES_DIR/kernel"
mkdir -p "$KERNEL_DIR"

echo "== Installing packages =="
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y curl iproute2 nftables e2fsprogs util-linux jq python3
fi

echo "== Installing Firecracker ${FC_VERSION} (${ARCH}) =="
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
BASE_URL="https://github.com/firecracker-microvm/firecracker/releases/download/v${FC_VERSION}"
curl -fsSL "${BASE_URL}/firecracker-v${FC_VERSION}-${ARCH}.tgz" -o "$TMP/fc.tgz"
tar -xzf "$TMP/fc.tgz" -C "$TMP"
sudo install -m 0755 "$TMP/release-v${FC_VERSION}-${ARCH}/firecracker-v${FC_VERSION}-${ARCH}" "$BIN_DIR/firecracker"
sudo install -m 0755 "$TMP/release-v${FC_VERSION}-${ARCH}/jailer-v${FC_VERSION}-${ARCH}" "$BIN_DIR/jailer"

echo "== Fetching guest kernel =="
# CI kernel compatible with Firecracker quickstart (x86_64). Adjust if needed.
KERNEL_URL="${KERNEL_URL:-https://s3.amazonaws.com/spec.ccfc.min/firecracker-ci/v1.10/${ARCH}/vmlinux-6.1.102}"
KERNEL_OUT="$KERNEL_DIR/$(basename "$KERNEL_URL")"
if [[ ! -f "$KERNEL_OUT" ]]; then
  curl -fsSL "$KERNEL_URL" -o "$KERNEL_OUT"
fi
ln -sfn "$KERNEL_OUT" "$KERNEL_DIR/vmlinux"

echo "== Writing VERSIONS =="
{
  echo "firecracker_version=${FC_VERSION}"
  echo "firecracker_arch=${ARCH}"
  echo "kernel_url=${KERNEL_URL}"
  echo "kernel_file=$(basename "$KERNEL_OUT")"
  echo "host_kernel=$(uname -r)"
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$ROOT_DIR/VERSIONS"

echo "== Done =="
firecracker --version | head -n1 || true
jailer --version | head -n1 || true
echo "Kernel: $KERNEL_DIR/vmlinux"