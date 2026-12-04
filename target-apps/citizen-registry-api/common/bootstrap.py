"""Initialisation commune d'une application : logs, erreurs, /data, contrat."""
import time

from flask import g, request

from .contract import register_contract
from .errors import register_error_handlers
from .logging_setup import setup_logging
from .seed import prepare_data_dir


def init_common(app) -> None:
    setup_logging(app, app.config["LOG_LEVEL"])
    app.json.sort_keys = False
    register_error_handlers(app)
    prepare_data_dir(app)

    @app.before_request
    def _start_timer():
        g._t0 = time.perf_counter()

    @app.after_request
    def _log_and_harden(response):
        elapsed = (time.perf_counter() - getattr(g, "_t0", time.perf_counter())) * 1000
        level = app.logger.debug if request.path == "/health" else app.logger.info
        level("%s %s -> %s (%.1f ms)", request.method, request.path, response.status_code, elapsed)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_contract(app)
    if app.config["ENABLE_VULN"]:
        app.logger.warning("ENABLE_VULN=1 : POST /debug/exec est ACTIF (laboratoire isolé uniquement)")
