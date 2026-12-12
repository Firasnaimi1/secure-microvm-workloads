"""Run a guest-system audit inside a running environment through /debug/exec.

The script prefers Lynis when available. When Lynis is not installed, it can
optionally fetch a portable Lynis copy into the guest temporary directory or
fall back to a built-in configuration audit so a report is still produced.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "attacks"))

import context  # noqa: E402

FALLBACK_AUDIT = r"""
set +e
echo "== basic identity =="
id 2>&1
uname -a 2>&1
echo
echo "== writable sensitive paths =="
for p in / /app /etc /usr/local/bin /usr/bin /bin /sbin /data; do
  if [ -e "$p" ]; then
    if [ -w "$p" ]; then echo "WRITABLE $p"; else echo "READ_ONLY $p"; fi
    ls -ld "$p" 2>&1 | sed "s/^/LS $p: /"
  fi
done
echo
echo "== mounts =="
cat /proc/1/mountinfo 2>/dev/null || mount 2>&1 || true
echo
echo "== capabilities =="
grep Cap /proc/self/status 2>/dev/null || true
echo
echo "== network listeners =="
ss -lntup 2>/dev/null || netstat -lntup 2>/dev/null || echo "ss/netstat unavailable"
echo
echo "== suid/sgid binaries (sample) =="
find / -xdev \( -perm -4000 -o -perm -2000 \) -type f 2>/dev/null | head -n 40
"""


def build_command(mode: str) -> str:
    fetch = r"""
LYNIS_BIN=""
if command -v lynis >/dev/null 2>&1; then
  LYNIS_BIN="$(command -v lynis)"
elif [ -x /tmp/lynis/lynis ]; then
  LYNIS_BIN="/tmp/lynis/lynis"
fi
if [ -z "$LYNIS_BIN" ] && [ "__FETCH__" = "1" ]; then
  mkdir -p /tmp 2>/dev/null || true
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL https://downloads.cisofy.com/lynis/lynis-3.1.2.tar.gz -o /tmp/lynis.tar.gz 2>/dev/null || true
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O /tmp/lynis.tar.gz https://downloads.cisofy.com/lynis/lynis-3.1.2.tar.gz 2>/dev/null || true
  fi
  if [ -f /tmp/lynis.tar.gz ]; then
    tar -xzf /tmp/lynis.tar.gz -C /tmp 2>/dev/null || true
  fi
  if [ -x /tmp/lynis/lynis ]; then
    LYNIS_BIN="/tmp/lynis/lynis"
  fi
fi
if [ -n "$LYNIS_BIN" ]; then
  echo "AUDIT_TOOL=lynis"
  echo "AUDIT_COMMAND=$LYNIS_BIN audit system --quick --no-colors"
  "$LYNIS_BIN" audit system --quick --no-colors 2>&1
  exit $?
fi
"""
    fetch = fetch.replace("__FETCH__", "1" if mode in ("auto", "fetch") else "0")
    if mode == "lynis":
        return fetch + "\necho AUDIT_TOOL=missing\necho LYNIS_NOT_INSTALLED\nexit 127\n"
    if mode == "fallback":
        return "echo AUDIT_TOOL=fallback\n" + FALLBACK_AUDIT + "\nexit 0\n"
    return fetch + "\necho AUDIT_TOOL=fallback\n" + FALLBACK_AUDIT + "\nexit 0\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, help="environment name, for example microvm")
    parser.add_argument("--app", required=True, choices=context.APPS)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--base-url")
    parser.add_argument("--mode", choices=("auto", "lynis", "fetch", "fallback"), default="auto",
                        help="audit mode: prefer Lynis, fetch portable Lynis, or use built-in fallback")
    args = parser.parse_args(argv)

    ctx = context.build_context(args.env, args.app, args.base_url)
    result = ctx.exec(build_command(args.mode), timeout=args.timeout)
    if not result.available:
        print("remote execution is unavailable; start the app with ENABLE_VULN=1", file=sys.stderr)
        return 3

    results_dir = HERE / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = results_dir / f"lynis-{args.env}-{args.app}-{stamp}.txt"
    body = result.output
    header = f"# guest audit\n# environment={args.env}\n# app={args.app}\n# timestamp={stamp}\n# exit_code={result.code}\n\n"
    path.write_text(header + body, encoding="utf-8")
    print(f"Report: {path}")

    if "LYNIS_NOT_INSTALLED" in body:
        print("Lynis is not installed in this environment.", file=sys.stderr)
        return 2
    return 0 if result.code in (0, None) else result.code


if __name__ == "__main__":
    raise SystemExit(main())
