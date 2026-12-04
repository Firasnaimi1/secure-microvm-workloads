"""Logs to standard output only."""
import logging
import sys


def setup_logging(app, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level, logging.INFO))
    # Flask adds a default stderr handler: remove it (everything goes to stdout).
    app.logger.handlers.clear()
    app.logger.propagate = True
