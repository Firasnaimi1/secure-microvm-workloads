"""Petits utilitaires HTTP réutilisables (corps JSON, pagination, dates)."""
from datetime import datetime, timezone

from flask import request

from .errors import ApiError


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json",
                       "Un corps JSON de type objet est requis (Content-Type: application/json).")
    return data


def int_arg(name: str, default: int, minimum: int = 1, maximum: int | None = None) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(400, "invalid_parameter", f"Paramètre '{name}' : entier attendu.")
    if value < minimum or (maximum is not None and value > maximum):
        bounds = f"entre {minimum} et {maximum}" if maximum is not None else f">= {minimum}"
        raise ApiError(400, "invalid_parameter", f"Paramètre '{name}' : valeur attendue {bounds}.")
    return value


def str_arg(name: str, max_len: int = 100) -> str | None:
    value = request.args.get(name)
    if value is None or value.strip() == "":
        return None
    value = value.strip()
    if len(value) > max_len:
        raise ApiError(400, "invalid_parameter", f"Paramètre '{name}' trop long (max {max_len}).")
    return value


def pagination(default_per_page: int = 20, max_per_page: int = 100) -> tuple[int, int]:
    return int_arg("page", 1), int_arg("per_page", default_per_page, 1, max_per_page)


def like_pattern(term: str) -> str:
    """Motif LIKE avec échappement (à utiliser avec ESCAPE '\\')."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
