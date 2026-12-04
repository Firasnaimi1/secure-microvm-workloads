"""Endpoints REST de citizen-registry-api."""
import sqlite3

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash

from auth import hash_token, issue_token, require_auth
from common.errors import ApiError
from common.http import iso_now, json_body, like_pattern, pagination, str_arg
from database import CITIZEN_COLUMNS, get_db
from validators import validate_citizen

bp = Blueprint("api", __name__)


def _get_citizen_or_404(citizen_id: int) -> sqlite3.Row:
    row = get_db().execute("SELECT * FROM citizens WHERE id = ?", (citizen_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", f"Citoyen {citizen_id} introuvable.")
    return row


@bp.get("/")
def index():
    return jsonify(
        service="citizen-registry-api", version="1.0.0",
        endpoints=["GET /health", "POST /auth/login", "POST /auth/logout", "GET /auth/me",
                   "GET /api/citizens", "GET /api/citizens/<id>", "POST /api/citizens",
                   "PUT|PATCH /api/citizens/<id>", "DELETE /api/citizens/<id>", "GET /api/stats"],
    )


# ---------------------------------------------------------------- Authentification
@bp.post("/auth/login")
def login():
    data = json_body()
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        raise ApiError(400, "invalid_request", "'username' et 'password' (chaînes) sont requis.")
    user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        raise ApiError(401, "invalid_credentials", "Identifiants invalides.")
    token, expires_at = issue_token(user["id"])
    return jsonify(token=token, token_type="Bearer", expires_at=expires_at, role=user["role"])


@bp.post("/auth/logout")
@require_auth("reader")
def logout():
    db = get_db()
    db.execute("DELETE FROM tokens WHERE token_hash = ?", (g.user["token_hash"],))
    db.commit()
    return "", 204


@bp.get("/auth/me")
@require_auth("reader")
def me():
    return jsonify(username=g.user["username"], role=g.user["role"], expires_at=g.user["expires_at"])


# ---------------------------------------------------------------- Citoyens
@bp.get("/api/citizens")
@require_auth("reader")
def list_citizens():
    page, per_page = pagination()
    q, city = str_arg("q"), str_arg("city")
    where, params = [], []
    if q:
        pattern = like_pattern(q)
        where.append("(last_name LIKE ? ESCAPE '\\' OR first_name LIKE ? ESCAPE '\\' "
                     "OR national_id LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\')")
        params += [pattern] * 4
    if city:
        where.append("city = ?")
        params.append(city)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM citizens {clause}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT * FROM citizens {clause} ORDER BY id LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()
    return jsonify(items=[dict(r) for r in rows], page=page, per_page=per_page, total=total)


@bp.get("/api/citizens/<int:citizen_id>")
@require_auth("reader")
def get_citizen(citizen_id):
    return jsonify(dict(_get_citizen_or_404(citizen_id)))


@bp.post("/api/citizens")
@require_auth("admin")
def create_citizen():
    clean = validate_citizen(json_body())
    now = iso_now()
    db = get_db()
    columns = list(CITIZEN_COLUMNS)
    values = [clean.get(c) for c in columns]
    try:
        cur = db.execute(
            f"INSERT INTO citizens ({', '.join(columns)}, created_at, updated_at) "
            f"VALUES ({', '.join('?' * len(columns))}, ?, ?)", values + [now, now])
        db.commit()
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "Un citoyen avec ce national_id existe déjà.")
    response = jsonify(dict(_get_citizen_or_404(cur.lastrowid)))
    response.status_code = 201
    response.headers["Location"] = f"/api/citizens/{cur.lastrowid}"
    return response


@bp.route("/api/citizens/<int:citizen_id>", methods=["PUT", "PATCH"])
@require_auth("admin")
def update_citizen(citizen_id):
    _get_citizen_or_404(citizen_id)
    partial = request.method == "PATCH"
    clean = validate_citizen(json_body(), partial=partial)
    if not partial:  # PUT : remplacement complet, les champs optionnels absents sont vidés
        clean = {c: clean.get(c) for c in CITIZEN_COLUMNS}
    assignments = ", ".join(f"{col} = ?" for col in clean)  # colonnes issues d'une liste blanche
    db = get_db()
    try:
        db.execute(f"UPDATE citizens SET {assignments}, updated_at = ? WHERE id = ?",
                   list(clean.values()) + [iso_now(), citizen_id])
        db.commit()
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict", "Un citoyen avec ce national_id existe déjà.")
    return jsonify(dict(_get_citizen_or_404(citizen_id)))


@bp.delete("/api/citizens/<int:citizen_id>")
@require_auth("admin")
def delete_citizen(citizen_id):
    _get_citizen_or_404(citizen_id)
    db = get_db()
    db.execute("DELETE FROM citizens WHERE id = ?", (citizen_id,))
    db.commit()
    return "", 204


@bp.get("/api/stats")
@require_auth("reader")
def stats():
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]
    by_city = db.execute(
        "SELECT COALESCE(city, '(inconnue)') AS city, COUNT(*) AS count FROM citizens "
        "GROUP BY city ORDER BY count DESC, city LIMIT 10").fetchall()
    return jsonify(total=total, top_cities=[dict(r) for r in by_city])
