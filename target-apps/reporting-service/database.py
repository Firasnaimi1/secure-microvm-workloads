"""SQLite (/data/reporting.db) : métadonnées des jeux de données et des rapports.
Les CSV importés vivent dans /data/imports, les rapports générés dans /data/reports."""
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    delimiter TEXT NOT NULL,
    n_rows INTEGER NOT NULL,
    n_columns INTEGER NOT NULL,
    columns TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def data_paths(config) -> tuple[Path, Path]:
    base = Path(config["DATA_DIR"])
    return base / "imports", base / "reports"


def _db_file(config) -> Path:
    return Path(config["DATA_DIR"]) / "reporting.db"


def connect(config) -> sqlite3.Connection:
    conn = sqlite3.connect(_db_file(config), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config)
    return g.db


def close_db(_exc=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(app) -> None:
    for folder in data_paths(app.config):
        folder.mkdir(parents=True, exist_ok=True)
    conn = connect(app.config)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
