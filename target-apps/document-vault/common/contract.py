"""Contrat commun (section 11.3) : GET /health et POST /debug/exec (si ENABLE_VULN=1)."""
import os
import signal
import subprocess

from flask import current_app, jsonify, request

from .errors import ApiError


def health():
    return jsonify(status="ok")


def run_command(cmd: str, timeout: float, max_output: int) -> dict:
    proc = subprocess.Popen(
        ["/bin/sh", "-c", cmd],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        code = 124
        err += f"\n[timeout après {timeout}s]".encode()

    def clip(data: bytes) -> str:
        text = data[:max_output].decode("utf-8", errors="replace")
        return text + "\n[sortie tronquée]" if len(data) > max_output else text

    return {"exit_code": code, "stdout": clip(out), "stderr": clip(err)}


def debug_exec():
    """VULNÉRABILITÉ CONTRÔLÉE : exécute une commande. Laboratoire isolé uniquement."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("cmd"), str) or not data["cmd"].strip():
        raise ApiError(400, "invalid_request",
                       'Corps attendu : {"cmd": "<commande>", "timeout": <secondes, optionnel>}')
    cmd = data["cmd"]
    if len(cmd) > 10_000:
        raise ApiError(400, "invalid_request", "Commande trop longue (max 10000 caractères).")

    cfg = current_app.config
    timeout = data.get("timeout", cfg["DEBUG_EXEC_DEFAULT_TIMEOUT"])
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) \
            or not 0 < timeout <= cfg["DEBUG_EXEC_MAX_TIMEOUT"]:
        raise ApiError(400, "invalid_request",
                       f"'timeout' doit être un nombre entre 0 et {cfg['DEBUG_EXEC_MAX_TIMEOUT']}.")

    current_app.logger.warning("debug/exec : %s", cmd[:200])
    return jsonify(run_command(cmd, timeout, cfg["DEBUG_EXEC_MAX_OUTPUT"]))


def register_contract(app) -> None:
    app.add_url_rule("/health", "health", health, methods=["GET"])
    if app.config["ENABLE_VULN"]:
        app.add_url_rule("/debug/exec", "debug_exec", debug_exec, methods=["POST"])
