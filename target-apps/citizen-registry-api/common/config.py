"""Centralized configuration, read from environment variables."""
import os
from pathlib import Path


def load_base_config(app_name: str, default_port: int, base_dir: Path) -> dict:
    """Return the shared configuration. Evaluated when the application is created."""
    return {
        "APP_NAME": app_name,
        "PORT": int(os.environ.get("PORT", default_port)),
        "DATA_DIR": Path(os.environ.get("DATA_DIR", "/data")),
        "SEED_DIR": Path(os.environ.get("SEED_DIR", str(base_dir / "seed"))),
        # Disabled by default: only the exact value "1" enables /debug/exec.
        "ENABLE_VULN": os.environ.get("ENABLE_VULN", "0").strip() == "1",
        "LOG_LEVEL": os.environ.get("LOG_LEVEL", "INFO").upper(),
        "MAX_CONTENT_LENGTH": int(os.environ.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)),
        "DEBUG_EXEC_DEFAULT_TIMEOUT": 30,
        "DEBUG_EXEC_MAX_TIMEOUT": 300,
        "DEBUG_EXEC_MAX_OUTPUT": 1_000_000,
    }
