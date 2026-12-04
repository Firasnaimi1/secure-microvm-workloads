"""SQLite (/data/vault.db) pour les métadonnées ; les fichiers vivent dans /data/documents."""
import shutil
import sqlite3
from pathlib import Path

from flask import current_app, g

from common.seed import load_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    classification TEXT NOT NULL,
    owner TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_classification ON documents(classification);
"""

COLUMNS = ("id", "title", "original_filename", "stored_name", "mime_type", "size_bytes",
           "sha256", "classification", "owner", "created_at")


def _db_file(config) -> Path:
    return Path(config["DATA_DIR"]) / "vault.db"


def docs_dir(config) -> Path:
    return Path(config["DATA_DIR"]) / "documents"


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect(_db_file(current_app.config))
    return g.db


def close_db(_exc=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(app) -> None:
    """Crée le schéma et charge les documents fictifs de seed/ (idempotent)."""
    target = docs_dir(app.config)
    target.mkdir(parents=True, exist_ok=True)
    conn = _connect(_db_file(app.config))
    try:
        conn.executescript(SCHEMA)
        seed_dir = Path(app.config["SEED_DIR"])
        loaded = 0
        for doc in load_json(seed_dir / "documents.json"):
            if conn.execute("SELECT 1 FROM documents WHERE id = ?", (doc["id"],)).fetchone():
                continue
            shutil.copyfile(seed_dir / "documents" / doc["source_file"], target / doc["stored_name"])
            conn.execute(
                f"INSERT INTO documents ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                tuple(doc[c] for c in COLUMNS))
            loaded += 1
        conn.commit()
        if loaded:
            app.logger.info("Seed : %d documents fictifs", loaded)
    finally:
        conn.close()
