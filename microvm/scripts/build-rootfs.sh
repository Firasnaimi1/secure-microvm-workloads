#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $(basename "$0") <citizen-registry-api|document-vault|reporting-service>" >&2
  exit 1
}

[[ $# -eq 1 ]] || usage
APP="$1"
case "$APP" in
  citizen-registry-api) PORT=8001; NET_OCTET=1 ;;
  document-vault)       PORT=8002; NET_OCTET=2 ;;
  reporting-service)    PORT=8003; NET_OCTET=3 ;;
  *) echo "Unknown app: $APP" >&2; exit 1 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
IMAGES_DIR="$ROOT_DIR/images"
ROOTFS_DIR="$IMAGES_DIR/rootfs"
DATA_DIR_IMG="$IMAGES_DIR/data"
mkdir -p "$ROOTFS_DIR" "$DATA_DIR_IMG" "$ROOT_DIR/logs" "$ROOT_DIR/sockets"

IMAGE="lab/$APP"
ROOTFS="$ROOTFS_DIR/${APP}.ext4"
DATA_IMG="$DATA_DIR_IMG/${APP}-data.ext4"
SIZE_MB="${ROOTFS_SIZE_MB:-512}"
DATA_SIZE_MB="${DATA_SIZE_MB:-256}"

command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 1; }
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "Image not found: $IMAGE (build target-apps first)" >&2; exit 1; }

echo "== Building rootfs for $APP =="
dd if=/dev/zero of="$ROOTFS" bs=1M count="$SIZE_MB" status=none
mkfs.ext4 -F -q "$ROOTFS"

MNT="$(mktemp -d)"
cleanup() { umount "$MNT" >/dev/null 2>&1 || true; rmdir "$MNT" >/dev/null 2>&1 || true; }
trap cleanup EXIT
mount -o loop "$ROOTFS" "$MNT"

CID="$(docker create "$IMAGE" /bin/true)"
trap 'docker rm -f "$CID" >/dev/null 2>&1 || true; cleanup' EXIT
docker export "$CID" | tar -C "$MNT" -xf -
docker rm -f "$CID" >/dev/null 2>&1 || true
trap cleanup EXIT

mkdir -p "$MNT/data"
cat > "$MNT/sbin/app-init" <<INIT
#!/bin/sh
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
mkdir -p /dev/pts /dev/shm /run /tmp
mount -t devpts devpts /dev/pts 2>/dev/null || true
mount -t tmpfs tmpfs /run 2>/dev/null || true
mount -t tmpfs tmpfs /tmp 2>/dev/null || true
chmod 1777 /tmp /run || true
ip link set lo up
ip addr add 172.16.${NET_OCTET}.2/30 dev eth0
ip link set eth0 up
ip route add default via 172.16.${NET_OCTET}.1
mkdir -p /data
if [ -b /dev/vdb ]; then
  mount /dev/vdb /data || true
fi
if [ -c /dev/ttyS0 ]; then exec > /dev/ttyS0 2>&1; fi
set -eux
export DATA_DIR=/data
export PORT=${PORT}
export ENABLE_VULN=\${ENABLE_VULN:-0}
if grep -q "LAB_VULN=1" /proc/cmdline 2>/dev/null; then export ENABLE_VULN=1; fi
export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export HOME=/tmp
export TMPDIR=/tmp
export GUNICORN_CMD_ARGS="--bind=0.0.0.0:${PORT} --workers=1 --threads=4 --timeout=60 --access-logfile=- --worker-tmp-dir /tmp --chdir /app"
cd /tmp
exec /usr/local/bin/gunicorn "app:create_app()"
INIT
chmod +x "$MNT/sbin/app-init"

umount "$MNT"
rmdir "$MNT"
trap - EXIT

echo "== Building data disk for $APP =="
dd if=/dev/zero of="$DATA_IMG" bs=1M count="$DATA_SIZE_MB" status=none
mkfs.ext4 -F -q "$DATA_IMG"

echo "Rootfs: $ROOTFS"
echo "Data:   $DATA_IMG"