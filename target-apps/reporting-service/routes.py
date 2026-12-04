"""Endpoints REST de reporting-service."""
import json
import re
import uuid

from flask import Blueprint, Response, current_app, jsonify, request
from werkzeug.utils import secure_filename

from common.errors import ApiError
from common.http import int_arg, iso_now, json_body, pagination, str_arg
from database import data_paths, get_db
from reports import build_report, render_markdown
from service import (create_dataset, dataset_to_dict, delete_dataset, get_dataset_row, load_parsed)
from stats import aggregate, column_stats

bp = Blueprint("api", __name__)
_REPORT_ID = re.compile(r"^[0-9a-f]{32}$")


@bp.get("/")
def index():
    return jsonify(
        service="reporting-service", version="1.0.0",
        endpoints=["GET /health", "POST /api/datasets (multipart CSV)", "GET /api/datasets",
                   "GET /api/datasets/<id>", "GET /api/datasets/<id>/preview",
                   "GET /api/datasets/<id>/stats", "GET /api/datasets/<id>/aggregate",
                   "DELETE /api/datasets/<id>", "POST /api/datasets/<id>/reports",
                   "GET /api/reports", "GET /api/reports/<id>?format=json|md"])


# ---------------------------------------------------------------- jeux de données
@bp.post("/api/datasets")
def import_dataset():
    file = request.files.get("file")
    if file is None:
        raise ApiError(422, "validation_error", "Champ multipart 'file' requis.",
                       details={"file": "champ obligatoire"})
    filename = secure_filename(file.filename or "")
    if not filename.lower().endswith(".csv"):
        raise ApiError(415, "unsupported_type", "Seuls les fichiers .csv sont acceptés.")
    name = (request.form.get("name") or filename.rsplit(".", 1)[0]).strip()
    if not name or len(name) > 100:
        raise ApiError(422, "validation_error", "Nom invalide.", details={"name": "1 à 100 caractères"})
    limit = current_app.config["MAX_CONTENT_LENGTH"]
    raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ApiError(413, "payload_too_large", f"Fichier trop volumineux (max {limit} octets).")
    dataset = create_dataset(get_db(), current_app.config, name, filename, raw,
                             request.form.get("delimiter") or None)
    response = jsonify(dataset)
    response.status_code = 201
    response.headers["Location"] = f"/api/datasets/{dataset['id']}"
    return response


@bp.get("/api/datasets")
def list_datasets():
    page, per_page = pagination()
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]
    rows = db.execute("SELECT * FROM datasets ORDER BY id LIMIT ? OFFSET ?",
                      (per_page, (page - 1) * per_page)).fetchall()
    return jsonify(items=[dataset_to_dict(r) for r in rows], page=page, per_page=per_page, total=total)


@bp.get("/api/datasets/<int:dataset_id>")
def get_dataset(dataset_id):
    return jsonify(dataset_to_dict(get_dataset_row(dataset_id)))


@bp.get("/api/datasets/<int:dataset_id>/preview")
def preview(dataset_id):
    limit = int_arg("limit", 10, 1, 100)
    parsed = load_parsed(get_dataset_row(dataset_id))
    return jsonify(columns=parsed.columns, limit=limit,
                   rows=[dict(zip(parsed.columns, r)) for r in parsed.rows[:limit]])


@bp.get("/api/datasets/<int:dataset_id>/stats")
def dataset_stats(dataset_id):
    row = get_dataset_row(dataset_id)
    parsed = load_parsed(row)
    return jsonify(dataset_id=dataset_id, rows=len(parsed.rows),
                   columns=column_stats(parsed.columns, parsed.rows))


@bp.get("/api/datasets/<int:dataset_id>/aggregate")
def dataset_aggregate(dataset_id):
    group_by, func, metric = str_arg("group_by"), str_arg("func") or "count", str_arg("metric")
    if not group_by:
        raise ApiError(400, "invalid_parameter", "Paramètre 'group_by' requis.")
    parsed = load_parsed(get_dataset_row(dataset_id))
    return jsonify(aggregate(parsed.columns, parsed.rows, group_by, func, metric))


@bp.delete("/api/datasets/<int:dataset_id>")
def remove_dataset(dataset_id):
    delete_dataset(get_dataset_row(dataset_id))
    return "", 204


# ---------------------------------------------------------------- rapports
@bp.post("/api/datasets/<int:dataset_id>/reports")
def create_report(dataset_id):
    row = get_dataset_row(dataset_id)
    body = request.get_json(silent=True) if request.data else {}
    if not isinstance(body, dict):
        raise ApiError(400, "invalid_json", "Corps JSON de type objet attendu (ou vide).")
    title = body.get("title") or f"Rapport — {row['name']}"
    if not isinstance(title, str) or not title.strip() or len(title) > 150:
        raise ApiError(422, "validation_error", "Titre invalide.", details={"title": "1 à 150 caractères"})
    parsed = load_parsed(row)
    report_id = uuid.uuid4().hex
    report = build_report(report_id, title.strip(), dataset_to_dict(row), parsed.columns, parsed.rows)
    _, reports_dir = data_paths(current_app.config)
    (reports_dir / f"{report_id}.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    db = get_db()
    db.execute("INSERT INTO reports (id, dataset_id, title, created_at) VALUES (?, ?, ?, ?)",
               (report_id, dataset_id, report["title"], iso_now()))
    db.commit()
    response = jsonify(id=report_id, dataset_id=dataset_id, title=report["title"],
                       url=f"/api/reports/{report_id}")
    response.status_code = 201
    response.headers["Location"] = f"/api/reports/{report_id}"
    return response


@bp.get("/api/reports")
def list_reports():
    page, per_page = pagination()
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    rows = db.execute("SELECT * FROM reports ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
                      (per_page, (page - 1) * per_page)).fetchall()
    return jsonify(items=[dict(r) for r in rows], page=page, per_page=per_page, total=total)


@bp.get("/api/reports/<report_id>")
def get_report(report_id):
    fmt = (str_arg("format", 10) or "json").lower()
    if fmt not in ("json", "md"):
        raise ApiError(400, "invalid_parameter", "format : json ou md")
    exists = _REPORT_ID.match(report_id) and get_db().execute(
        "SELECT 1 FROM reports WHERE id = ?", (report_id,)).fetchone()
    _, reports_dir = data_paths(current_app.config)
    path = reports_dir / f"{report_id}.json"
    if not exists or not path.is_file():
        raise ApiError(404, "not_found", "Rapport introuvable.")
    report = json.loads(path.read_text(encoding="utf-8"))
    if fmt == "md":
        return Response(render_markdown(report), mimetype="text/markdown")
    return jsonify(report)
