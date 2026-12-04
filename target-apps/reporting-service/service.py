"""Opérations sur les jeux de données : import, lecture, suppression."""
import hashlib
import json
import os
import uuid

from flask import current_app

from common.errors import ApiError
from common.http import iso_now
from csv_service import ParsedCsv, parse_csv
from database import data_paths, get_db


def dataset_to_dict(row) -> dict:
    d = dict(row)
    d["columns"] = json.loads(d["columns"])
    d.pop("stored_name", None)
    return d


def create_dataset(conn, config, name: str, filename: str, raw: bytes, delimiter: str | None = None) -> dict:
    parsed = parse_csv(raw, delimiter)
    imports_dir, _ = data_paths(config)
    stored_name = f"{uuid.uuid4().hex}.csv"
    tmp = imports_dir / (stored_name + ".part")
    tmp.write_bytes(raw)
    os.replace(tmp, imports_dir / stored_name)
    try:
        cur = conn.execute(
            "INSERT INTO datasets (name, original_filename, stored_name, delimiter, n_rows, n_columns, "
            "columns, size_bytes, sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, filename, stored_name, parsed.delimiter, len(parsed.rows), len(parsed.columns),
             json.dumps(parsed.columns, ensure_ascii=False), len(raw), hashlib.sha256(raw).hexdigest(),
             iso_now()))
        conn.commit()
    except Exception:
        (imports_dir / stored_name).unlink(missing_ok=True)
        raise
    return dataset_to_dict(conn.execute("SELECT * FROM datasets WHERE id = ?", (cur.lastrowid,)).fetchone())


def get_dataset_row(dataset_id: int):
    row = get_db().execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", f"Jeu de données {dataset_id} introuvable.")
    return row


def load_parsed(row) -> ParsedCsv:
    imports_dir, _ = data_paths(current_app.config)
    path = imports_dir / row["stored_name"]
    if not path.is_file():
        raise ApiError(404, "not_found", "Fichier CSV absent du stockage.")
    return parse_csv(path.read_bytes(), row["delimiter"])


def delete_dataset(row) -> None:
    db = get_db()
    imports_dir, reports_dir = data_paths(current_app.config)
    for rep in db.execute("SELECT id FROM reports WHERE dataset_id = ?", (row["id"],)).fetchall():
        (reports_dir / f"{rep['id']}.json").unlink(missing_ok=True)
    db.execute("DELETE FROM datasets WHERE id = ?", (row["id"],))
    db.commit()
    (imports_dir / row["stored_name"]).unlink(missing_ok=True)


def seed_datasets(app, conn) -> None:
    """Importe les CSV fictifs de seed/ (idempotent, par nom)."""
    from pathlib import Path
    from common.seed import load_json
    seed_dir = Path(app.config["SEED_DIR"])
    for item in load_json(seed_dir / "datasets.json"):
        if conn.execute("SELECT 1 FROM datasets WHERE name = ?", (item["name"],)).fetchone():
            continue
        create_dataset(conn, app.config, item["name"], item["file"], (seed_dir / item["file"]).read_bytes())
        app.logger.info("Seed : jeu de données %s", item["name"])
