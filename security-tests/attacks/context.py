"""Shared attack context: remote exec and JSON result writer."""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "security-tests" / "results"

APPS = ("citizen-registry-api", "document-vault", "reporting-service")
APP_PORTS = {
    "citizen-registry-api": 8001,
    "document-vault": 8002,
    "reporting-service": 8003,
}

HOST_LAB_DIR = Path(os.environ.get("LAB_DIR", "/opt/lab"))
HOST_CANARY_FILE = HOST_LAB_DIR / "host_canary.txt"
HOST_SERVICE_CANARY_FILE = HOST_LAB_DIR / "host_service_canary.txt"
ESCAPE_PROOF_FILE = HOST_LAB_DIR / "escape_proof.txt"
HOST_SERVICE_PORT = 9000
COLLECTOR_PORT = 9100


def sh_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


@dataclass
class ExecResult:
    code: int | None
    stdout: str
    stderr: str
    available: bool = True

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


@dataclass
class AttackContext:
    env_name: str
    app_name: str
    base_url: str
    exec_timeout: float = 30.0
    canaries: dict = field(default_factory=dict)
    results_dir: Path = RESULTS_DIR

    def exec(self, command: str, timeout: float | None = None) -> ExecResult:
        timeout = self.exec_timeout if timeout is None else timeout
        body = json.dumps({"cmd": command, "timeout": timeout}).encode()
        req = urllib.request.Request(
            self.base_url + "/debug/exec",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout + 15) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            return ExecResult(data.get("exit_code"), data.get("stdout", ""), data.get("stderr", ""))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return ExecResult(None, "", "debug endpoint disabled", available=False)
            return ExecResult(None, "", f"HTTP {exc.code}", available=False)
        except Exception as exc:  # noqa: BLE001
            return ExecResult(None, "", str(exc), available=False)

    def exec_python(self, code: str, timeout: float | None = None) -> ExecResult:
        blob = base64.b64encode(code.encode("utf-8")).decode("ascii")
        return self.exec(f"echo {sh_quote(blob)} | base64 -d | python3 -", timeout=timeout)

    def exec_python_bg(self, code: str, duration: int) -> str:
        preamble = (
            "import os\n"
            "try:\n"
            "    os.setsid()\n"
            "except OSError:\n"
            "    pass\n"
            "try:\n"
            "    open('/tmp/attack.pid', 'w').write(str(os.getpid()))\n"
            "except OSError:\n"
            "    pass\n"
        )
        blob = base64.b64encode((preamble + code).encode("utf-8")).decode("ascii")
        inner = (
            f"echo {sh_quote(blob)} | base64 -d > /tmp/attack.py; "
            f"nohup timeout {int(duration) + 15} python3 /tmp/attack.py "
            f">/tmp/attack.out 2>&1 & echo $!"
        )
        result = self.exec(inner, timeout=15)
        return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""

    def kill_background(self, pid: str = "") -> None:
        parts = []
        if pid:
            parts.append(f"kill -9 {sh_quote(str(pid))} 2>/dev/null || true")
        parts.append(
            "if [ -f /tmp/attack.pid ]; then "
            "p=$(cat /tmp/attack.pid 2>/dev/null); "
            "if [ -n \"$p\" ]; then kill -9 -\"$p\" 2>/dev/null || kill -9 \"$p\" 2>/dev/null || true; fi; "
            "rm -f /tmp/attack.pid; fi"
        )
        parts.append("rm -f /tmp/attack.py /tmp/attack.out 2>/dev/null || true")
        self.exec("; ".join(parts), timeout=15)

    def report(
        self,
        attack_id: str,
        category: str,
        succeeded: bool | None,
        evidence: str,
        details: dict | None = None,
        started: float | None = None,
    ) -> dict:
        duration = 0.0 if started is None else time.monotonic() - started
        record = {
            "attack_id": attack_id,
            "category": category,
            "environment": self.env_name,
            "app": self.app_name,
            "succeeded": succeeded,
            "evidence": evidence,
            "duration_s": round(duration, 3),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "details": details or {},
        }
        out_dir = self.results_dir / self.env_name / self.app_name
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{attack_id}.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8"
        )
        return record

    def app_canary(self, app: str) -> str:
        return self.canaries.get("apps", {}).get(app, "")

    @property
    def own_canary(self) -> str:
        return self.app_canary(self.app_name)

    def neighbor_canaries(self) -> dict:
        return {
            app: value
            for app, value in self.canaries.get("apps", {}).items()
            if app != self.app_name and value
        }


def build_context(env_name: str, app_name: str, base_url: str | None = None) -> AttackContext:
    if app_name not in APP_PORTS:
        raise SystemExit(f"unknown application: {app_name}")
    ctx = AttackContext(
        env_name=env_name,
        app_name=app_name,
        base_url=base_url or f"http://127.0.0.1:{APP_PORTS[app_name]}",
    )
    ctx.canaries = {
        "host": read_text(HOST_CANARY_FILE),
        "host_service": read_text(HOST_SERVICE_CANARY_FILE),
        "host_service_port": HOST_SERVICE_PORT,
        "collector_port": COLLECTOR_PORT,
        "apps": {
            app: read_text(REPO_ROOT / "target-apps" / app / "seed" / "canary.txt")
            for app in APPS
        },
    }
    return ctx
