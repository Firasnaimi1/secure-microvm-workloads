"""Journaux vers la sortie standard uniquement."""
import logging
import sys


def setup_logging(app, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level, logging.INFO))
    # Flask ajoute un handler stderr par défaut : on le retire (tout part sur stdout).
    app.logger.handlers.clear()
    app.logger.propagate = True
