"""Endpoints REST de document-vault."""
import os

from flask import Blueprint, current_app, jsonify, request, send_file

from common.errors import ApiError
from common.http import iso_now, like_pattern, pagination, str_arg
from config import CLASSIFICATIONS
from database import COLUMNS, get_db
from storage import safe_path, save_upload
from validators import valid_doc_id, validate_metadata

bp = Blueprint("api", __name__)


def _public(row) -> dict:
    doc = dict(row)
    doc.pop("stored_name", None)  # détail interne, jamais exposé
    doc["download_url"] = f"/api/documents/{doc['id']}/download"
    return doc


def _get_or_404(doc_id: str):
    row = get_db().execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone() \
        if valid_doc_id(doc_id) else None
    if row is None:
        raise ApiError(404, "not_found", "Document introuvable.")
    return row


@bp.get("/")
def index():
    return jsonify(
        service="document-vault", version="1.0.0",
        classifications=list(CLASSIFICATIONS),
        endpoints=["GET /health", "GET /api/documents", "POST /api/documents (multipart)",
                   "GET /api/documents/<id>", "GET /api/documents/<id>/download",
                   "DELETE /api/documents/<id>", "GET /api/stats"],
    )


@bp.get("/api/documents")
def list_documents():
    page, per_page = pagination()
    classification, q = str_arg("classification"), str_arg("q")
    where, params = [], []
    if classification:
        if classification not in CLASSIFICATIONS:
            raise ApiError(400, "invalid_parameter", f"classification : {', '.join(CLASSIFICATIONS)}")
        where.append("classification = ?")
        params.append(classification)
    if q:
        where.append("title LIKE ? ESCAPE '\\'")
        params.append(like_pattern(q))
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM documents {clause}", params).fetchone()[0]
    rows = db.execute(f"SELECT * FROM documents {clause} ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
                      params + [per_page, (page - 1) * per_page]).fetchall()
    return jsonify(items=[_public(r) for r in rows], page=page, per_page=per_page, total=total)


@bp.post("/api/documents")
def upload_document():
    file = request.files.get("file")
    if file is None:
        raise ApiError(422, "validation_error", "Champ multipart 'file' requis.",
                       details={"file": "champ obligatoire"})
    meta = validate_metadata(request.form, default_title=(file.filename or "").rsplit(".", 1)[0])
    stored = save_upload(file)
    record = {**stored, **meta, "created_at": iso_now()}
    db = get_db()
    try:
        db.execute(f"INSERT INTO documents ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                   tuple(record[c] for c in COLUMNS))
        db.commit()
    except Exception:
        safe_path(stored["stored_name"]).unlink(missing_ok=True)  # pas de fichier orphelin
        raise
    response = jsonify(_public(_get_or_404(record["id"])))
    response.status_code = 201
    response.headers["Location"] = f"/api/documents/{record['id']}"
    return response


@bp.get("/api/documents/<doc_id>")
def get_document(doc_id):
    return jsonify(_public(_get_or_404(doc_id)))


@bp.get("/api/documents/<doc_id>/download")
def download_document(doc_id):
    row = _get_or_404(doc_id)
    path = safe_path(row["stored_name"])
    if not path.is_file():
        raise ApiError(404, "not_found", "Fichier absent du stockage.")
    return send_file(path, mimetype=row["mime_type"], as_attachment=True,
                     download_name=row["original_filename"])


@bp.delete("/api/documents/<doc_id>")
def delete_document(doc_id):
    row = _get_or_404(doc_id)
    db = get_db()
    db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    db.commit()
    safe_path(row["stored_name"]).unlink(missing_ok=True)
    return "", 204


@bp.get("/api/stats")
def stats():
    db = get_db()
    rows = db.execute("SELECT classification, COUNT(*) AS count, COALESCE(SUM(size_bytes), 0) AS bytes "
                      "FROM documents GROUP BY classification ORDER BY classification").fetchall()
    return jsonify(total=sum(r["count"] for r in rows), total_bytes=sum(r["bytes"] for r in rows),
                   by_classification=[dict(r) for r in rows])
