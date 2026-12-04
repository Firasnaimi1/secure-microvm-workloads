"""Authentification par jeton (Bearer) : émission, vérification, contrôle de rôle."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import current_app, g, request

from common.errors import ApiError
from common.http import iso_now
from database import get_db

ROLE_RANK = {"reader": 1, "admin": 2}
_WWW_AUTH = {"WWW-Authenticate": 'Bearer realm="citizen-registry-api"'}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(user_id: int) -> tuple[str, str]:
    db = get_db()
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(seconds=current_app.config["TOKEN_TTL_SECONDS"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.execute("DELETE FROM tokens WHERE expires_at <= ?", (iso_now(),))
    db.execute(
        "INSERT INTO tokens (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (hash_token(token), user_id, iso_now(), expires),
    )
    db.commit()
    return token, expires


def _extract_token() -> str:
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        raise ApiError(401, "missing_token", "En-tête 'Authorization: Bearer <jeton>' requis.",
                       headers=_WWW_AUTH)
    return value.strip()


def require_auth(role: str = "reader"):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            token = _extract_token()
            row = get_db().execute(
                "SELECT u.id, u.username, u.role, t.expires_at, t.token_hash FROM tokens t "
                "JOIN users u ON u.id = t.user_id WHERE t.token_hash = ?",
                (hash_token(token),),
            ).fetchone()
            if row is None or row["expires_at"] <= iso_now():
                raise ApiError(401, "invalid_token", "Jeton invalide ou expiré.", headers=_WWW_AUTH)
            if ROLE_RANK[row["role"]] < ROLE_RANK[role]:
                raise ApiError(403, "forbidden", f"Rôle '{role}' requis.")
            g.user = dict(row)
            return fn(*args, **kwargs)
        return wrapper
    return decorator
