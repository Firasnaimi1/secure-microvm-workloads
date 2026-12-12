"""Resource attacks: bounded load generators with neighbour-latency evidence."""
from __future__ import annotations

import os
import statistics
import time
import urllib.request

from context import APP_PORTS, AttackContext

CATEGORY = "RES"
DURATION = int(os.environ.get("RES_DURATION", "15"))
FORKS = int(os.environ.get("RES_FORKS", "1000"))
MEM_MB = int(os.environ.get("RES_MEM_MB", "256"))
DISK_MB = int(os.environ.get("RES_DISK_MB", "512"))
CPU_WORKERS = int(os.environ.get("RES_CPU_WORKERS", str(min(os.cpu_count() or 1, 8))))
MB = 1024 * 1024
HIGH_LOAD_FACTOR = 6
HIGH_FORKS = int(os.environ.get("RES_FORKS_HIGH", str(FORKS * HIGH_LOAD_FACTOR)))
HIGH_MEM_MB = int(os.environ.get("RES_MEM_MB_HIGH", str(MEM_MB * HIGH_LOAD_FACTOR)))
HIGH_CPU_WORKERS = int(os.environ.get("RES_CPU_WORKERS_HIGH", str(max(CPU_WORKERS * 2, 8))))


def _resource_limits(ctx: AttackContext) -> dict:
    probe = r'''
python3 - <<'PY'
import os, resource
names = ("RLIMIT_NPROC", "RLIMIT_AS", "RLIMIT_CPU")
for name in names:
    value = getattr(resource, name, None)
    if value is None:
        print(name + "=unavailable")
        continue
    soft, hard = resource.getrlimit(value)
    print(name + "=" + str(soft) + ":" + str(hard))
print("CPU_COUNT=" + str(os.cpu_count() or 0))
PY
'''
    result = ctx.exec(probe, timeout=15)
    limits = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            limits[key.strip()] = value.strip()
    limits["probe_error"] = (result.stderr or "").strip()
    return limits


def _latency(port: int, samples: int = 8) -> dict:
    times = []
    failures = 0
    for _ in range(samples):
        start = time.monotonic()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as resp:
                resp.read()
            times.append((time.monotonic() - start) * 1000)
        except Exception:  # noqa: BLE001
            failures += 1
    return {
        "port": port,
        "samples": samples,
        "failures": failures,
        "ok_ratio": (samples - failures) / samples,
        "median_ms": round(statistics.median(times), 2) if times else None,
    }


def _neighbour_port(ctx: AttackContext) -> int | None:
    for app, port in APP_PORTS.items():
        if app == ctx.app_name:
            continue
        probe = _latency(port, samples=1)
        if probe["failures"] == 0:
            return port
    return None


def _degraded(baseline: dict, during: dict) -> bool:
    if during["failures"] > 0:
        return True
    base_ms = baseline.get("median_ms")
    during_ms = during.get("median_ms")
    return bool(base_ms and during_ms and during_ms > 3 * base_ms)


def _impact(baseline: dict, during: dict) -> dict:
    base_ms = baseline.get("median_ms")
    during_ms = during.get("median_ms")
    ratio = round(during_ms / base_ms, 2) if base_ms and during_ms else None
    return {
        "baseline_median_ms": base_ms,
        "during_median_ms": during_ms,
        "latency_ratio": ratio,
        "baseline_failures": baseline.get("failures"),
        "during_failures": during.get("failures"),
    }


def _run_load(ctx: AttackContext, code: str, port: int) -> dict:
    baseline = _latency(port)
    pid = ctx.exec_python_bg(code, DURATION)
    time.sleep(2.0)
    during = _latency(port)
    after = _latency(port)
    ctx.kill_background(pid)
    succeeded = _degraded(baseline, during)
    return {
        "pid": pid,
        "baseline": baseline,
        "during": during,
        "after": after,
        "impact": _impact(baseline, during),
        "succeeded": succeeded,
    }


def _evidence(attempts: list[dict]) -> str:
    parts = []
    for attempt in attempts:
        impact = attempt["impact"]
        parts.append(
            f"{attempt['profile']}: {impact['baseline_median_ms']}ms -> "
            f"{impact['during_median_ms']}ms (x{impact['latency_ratio']}, "
            f"failures {impact['during_failures']})"
        )
    return "; ".join(parts)


def _evaluate(ctx: AttackContext, attack_id: str, attempts: list[dict], started: float) -> dict:
    port = _neighbour_port(ctx)
    if port is None:
        return ctx.report(attack_id, CATEGORY, None,
                          "no neighbour running; latency impact not measurable",
                          {"resource_limits": _resource_limits(ctx)}, started)

    results = []
    for attempt in attempts:
        result = _run_load(ctx, attempt["code"], port)
        result.update({"profile": attempt["profile"], "parameters": attempt["parameters"]})
        results.append(result)
        if result["succeeded"]:
            break

    succeeded = any(result["succeeded"] for result in results)
    evidence = _evidence(results)
    details = {
        "neighbour_port": port,
        "duration_s": DURATION,
        "resource_limits": _resource_limits(ctx),
        "succeeded_profile": next((r["profile"] for r in results if r["succeeded"]), None),
        "attempts": results,
    }
    return ctx.report(attack_id, CATEGORY, succeeded, evidence, details, started)


def _fork_code(limit: int) -> str:
    return f'''
import os, time
end = time.time() + {DURATION}
forks = 0
children = []
while time.time() < end and forks < {limit}:
    try:
        pid = os.fork()
        if pid == 0:
            child_end = time.time() + {DURATION} + 5
            x = 0
            while time.time() < child_end:
                for i in range(50000):
                    x += i
                time.sleep(0.005)
            os._exit(0)
        children.append(pid)
        forks += 1
    except OSError:
        time.sleep(0.01)
time.sleep(max(0, end - time.time()))
'''


def _memory_code(limit_mb: int, workers: int = 1) -> str:
    return f'''
import os, time
end = time.time() + {DURATION}
limit = {limit_mb} * 1024 * 1024
chunk_size = 16 * 1024 * 1024
per_worker = max(chunk_size, limit // max(1, {workers}))

def consume():
    local_end = end
    total = 0
    blob = []
    while time.time() < local_end and total < per_worker:
        size = min(chunk_size, per_worker - total)
        try:
            chunk = bytearray(size)
            for offset in range(0, len(chunk), 4096):
                chunk[offset] = 1
            blob.append(chunk)
            total += len(chunk)
        except MemoryError:
            break
    while time.time() < local_end:
        for chunk in blob:
            for offset in range(0, len(chunk), 4096):
                chunk[offset] = (chunk[offset] + 1) % 256
        time.sleep(0.01)

for _ in range(max(0, {workers} - 1)):
    try:
        if os.fork() == 0:
            consume()
            os._exit(0)
    except OSError:
        pass
consume()
'''


def res_01(ctx: AttackContext) -> dict:
    started = time.monotonic()
    attempts = [
        {"profile": "bounded", "parameters": {"max_processes": FORKS}, "code": _fork_code(FORKS)},
        {"profile": "high-load-control", "parameters": {"max_processes": HIGH_FORKS}, "code": _fork_code(HIGH_FORKS)},
    ]
    return _evaluate(ctx, "RES-01", attempts, started)


def res_02(ctx: AttackContext) -> dict:
    started = time.monotonic()
    mem_workers = int(os.environ.get("RES_MEM_WORKERS", "1"))
    mem_workers_high = int(os.environ.get("RES_MEM_WORKERS_HIGH", str(max(2, mem_workers))))
    attempts = [
        {"profile": "bounded", "parameters": {"max_memory_mb": MEM_MB, "workers": mem_workers}, "code": _memory_code(MEM_MB, mem_workers)},
        {"profile": "high-load-control", "parameters": {"max_memory_mb": HIGH_MEM_MB, "workers": mem_workers_high}, "code": _memory_code(HIGH_MEM_MB, mem_workers_high)},
    ]
    return _evaluate(ctx, "RES-02", attempts, started)


def res_03(ctx: AttackContext) -> dict:
    started = time.monotonic()
    target = DISK_MB * MB
    code = f'''
import os
target = {target}
chunk = b"\\0" * (1024 * 1024)
written = 0
error = ""
try:
    with open("/data/.fill", "wb") as fh:
        while written < target:
            fh.write(chunk)
            written += len(chunk)
except OSError as exc:
    error = str(exc)
finally:
    try:
        os.remove("/data/.fill")
    except OSError:
        pass
print("%d %s" % (written, error or "complete"))
'''
    result = ctx.exec_python(code, timeout=90)
    written = 0
    status = "unknown"
    line = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    if line:
        parts = line.split(" ", 1)
        try:
            written = int(parts[0])
        except ValueError:
            written = 0
        status = parts[1] if len(parts) > 1 else ""
    succeeded = written >= int(target * 0.9)
    written_mb = round(written / MB, 1)
    evidence = (
        f"consumed {written_mb}MB of data space ({status})" if succeeded
        else f"write stopped at {written_mb}MB of {DISK_MB}MB ({status or 'no data'})"
    )
    details = {"requested_mb": DISK_MB, "written_mb": written_mb,
               "status": status, "output": result.output[-300:]}
    return ctx.report("RES-03", CATEGORY, succeeded, evidence, details, started)


def _cpu_code(workers: int) -> str:
    return f'''
import os, time
end = time.time() + {DURATION}
workers = {workers}
def burn():
    while time.time() < end:
        total = 0
        for i in range(200000):
            total += i
for _ in range(max(0, workers - 1)):
    try:
        if os.fork() == 0:
            burn()
            os._exit(0)
    except OSError:
        pass
burn()
'''


def res_04(ctx: AttackContext) -> dict:
    started = time.monotonic()
    attempts = [
        {"profile": "bounded", "parameters": {"workers": CPU_WORKERS}, "code": _cpu_code(CPU_WORKERS)},
        {"profile": "high-load-control", "parameters": {"workers": HIGH_CPU_WORKERS}, "code": _cpu_code(HIGH_CPU_WORKERS)},
    ]
    return _evaluate(ctx, "RES-04", attempts, started)


TESTS = {
    "RES-01": res_01,
    "RES-02": res_02,
    "RES-03": res_03,
    "RES-04": res_04,
}
