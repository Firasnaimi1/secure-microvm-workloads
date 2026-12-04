import os
from pathlib import Path

from common.config import load_base_config

BASE_DIR = Path(__file__).resolve().parent


def build_config() -> dict:
    cfg = load_base_config("citizen-registry-api", 8001, BASE_DIR)
    cfg["TOKEN_TTL_SECONDS"] = int(os.environ.get("TOKEN_TTL_SECONDS", 3600))
    return cfg
