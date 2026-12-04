from pathlib import Path

from common.config import load_base_config

BASE_DIR = Path(__file__).resolve().parent

CLASSIFICATIONS = ("public", "interne", "confidentiel", "secret")
# extension -> type MIME servi au téléchargement
ALLOWED_EXTENSIONS = {
    "txt": "text/plain", "md": "text/markdown", "csv": "text/csv", "json": "application/json",
    "pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
}


def build_config() -> dict:
    return load_base_config("document-vault", 8002, BASE_DIR)
