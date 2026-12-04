from pathlib import Path

from common.config import load_base_config

BASE_DIR = Path(__file__).resolve().parent
MAX_ROWS = 100_000
MAX_COLUMNS = 50


def build_config() -> dict:
    return load_base_config("reporting-service", 8003, BASE_DIR)
