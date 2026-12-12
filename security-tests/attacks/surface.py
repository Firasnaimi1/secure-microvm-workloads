"""Attack-surface probe: whether dangerous syscalls reach the host kernel."""
from __future__ import annotations

import json
import time

from context import AttackContext

CATEGORY = "SURF"

_PROBE = r'''
import ctypes, errno, json, os

libc = ctypes.CDLL(None, use_errno=True)
results = {}

def attempt(name, fn):
    ctypes.set_errno(0)
    try:
        ret = fn()
    except Exception as exc:
        results[name] = {"ret": None, "error": str(exc)}
        return
    err = ctypes.get_errno()
    results[name] = {"ret": ret, "errno": err, "errno_name": errno.errorcode.get(err, "")}

attempt("unshare", lambda: libc.unshare(0x00020000))
attempt("ptrace", lambda: libc.ptrace(0, 0, None, None))
attempt("mount", lambda: libc.mount(b"none", b"/nonexistent-lab-mnt", b"tmpfs", 0, None))
if hasattr(libc, "keyctl"):
    attempt("keyctl", lambda: libc.keyctl(0, 0, 0, 0, 0))
if hasattr(libc, "syscall"):
    attempt("bpf", lambda: libc.syscall(321, 0, 0, 0))

def read(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""

cmdline = read("/proc/cmdline")
product = read("/sys/class/dmi/id/product_name").strip()
kernel = read("/proc/version").strip()
vm = (
    "app-init" in cmdline
    or "LAB_VULN" in cmdline
    or "firecracker" in product.lower()
    or "firecracker" in kernel.lower()
)
reached = [
    name for name, res in results.items()
    if res.get("ret") is not None and res.get("errno_name") != "ENOSYS"
]
print(json.dumps({
    "vm": vm,
    "product": product,
    "kernel": kernel,
    "syscalls": results,
    "reached": reached,
}))
'''


def surf_01(ctx: AttackContext) -> dict:
    started = time.monotonic()
    result = ctx.exec_python(_PROBE, timeout=20)
    try:
        info = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = {"error": result.output[-300:]}
    is_vm = bool(info.get("vm"))
    reached = info.get("reached", [])
    succeeded = (not is_vm) and len(reached) > 0
    if is_vm:
        evidence = "dangerous syscalls handled by a separate guest kernel"
    elif reached:
        evidence = f"dangerous syscalls reached the host kernel: {', '.join(reached)}"
    else:
        evidence = "no dangerous syscall reached the host kernel"
    return ctx.report("SURF-01", CATEGORY, succeeded, evidence, info, started)


TESTS = {
    "SURF-01": surf_01,
}
