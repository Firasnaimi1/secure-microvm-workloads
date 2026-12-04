"""Accès SQLite (/data/registry.db) et chargement des données fictives."""
import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

from common.http import iso_now
from common.seed import load_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'reader'))
);
CREATE TABLE IF NOT EXISTS tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS citizens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    national_id TEXT NOT NULL UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    address TEXT,
    city TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_citizens_last_name ON citizens(last_name);
CREATE INDEX IF NOT EXISTS idx_citizens_city ON citizens(city);
"""

CITIZEN_COLUMNS = ("national_id", "first_name", "last_name", "birth_date",
                   "email", "phone", "address", "city")


def _db_file(config) -> Path:
    return Path(config["DATA_DIR"]) / "registry.db"


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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
    """Crée le schéma puis charge seed/ si les tables sont vides (idempotent)."""
    conn = _connect(_db_file(app.config))
    try:
        conn.executescript(SCHEMA)
        seed_dir = Path(app.config["SEED_DIR"])
        now = iso_now()

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            users = load_json(seed_dir / "users.json")
            conn.executemany(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                [(u["username"], generate_password_hash(u["password"], method="pbkdf2:sha256"),
                  u["role"]) for u in users],
            )
            app.logger.info("Seed : %d utilisateurs", len(users))

        if conn.execute("SELECT COUNT(*) FROM citizens").fetchone()[0] == 0:
            citizens = load_json(seed_dir / "citizens.json")
            conn.executemany(
                f"INSERT INTO citizens ({', '.join(CITIZEN_COLUMNS)}, created_at, updated_at) "
                f"VALUES ({', '.join('?' * len(CITIZEN_COLUMNS))}, ?, ?)",
                [tuple(c[k] for k in CITIZEN_COLUMNS) + (now, now) for c in citizens],
            )
            app.logger.info("Seed : %d citoyens fictifs", len(citizens))
        conn.commit()
    finally:
        conn.close()
