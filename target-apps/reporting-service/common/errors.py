"""Erreurs JSON homogènes pour toutes les applications."""
from flask import jsonify
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status, code, message, details=None, headers=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def _build(status, code, message, details=None, headers=None):
    body = {"error": code, "message": message, "status": status}
    if details:
        body["details"] = details
    response = jsonify(body)
    response.status_code = status
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return _build(err.status, err.code, err.message, err.details, err.headers)

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        code = (err.name or "error").lower().replace(" ", "_")
        headers = {}
        if err.code == 405 and getattr(err, "valid_methods", None):
            headers["Allow"] = ", ".join(err.valid_methods)
        return _build(err.code or 500, code, err.description or err.name, headers=headers)

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception("Erreur interne non gérée : %s", err)
        return _build(500, "internal_error", "Erreur interne du serveur.")
