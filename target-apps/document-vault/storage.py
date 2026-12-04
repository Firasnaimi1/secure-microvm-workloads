"""Safe file storage: random name, allowlist, content checks."""
import hashlib
import os
import uuid
from pathlib import Path

from flask import current_app
from werkzeug.utils import secure_filename

from common.errors import ApiError
from config import ALLOWED_EXTENSIONS
from database import docs_dir

_MAGIC = {"pdf": (b"%PDF-",), "png": (b"\x89PNG\r\n\x1a\n",), "jpg": (b"\xff\xd8\xff",),
          "jpeg": (b"\xff\xd8\xff",)}
_TEXT = {"txt", "md", "csv", "json"}


def safe_path(stored_name: str) -> Path:
    """Path of a stored file, guaranteed to be inside /data/documents."""
    base = docs_dir(current_app.config).resolve()
    path = (base / stored_name).resolve()
    if path.parent != base:
        raise ApiError(404, "not_found", "Document not found.")
    return path


def save_upload(file_storage) -> dict:
    original = secure_filename(file_storage.filename or "")
    if not original or "." not in original:
        raise ApiError(422, "invalid_file", "Invalid filename or missing extension.")
    ext = original.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ApiError(415, "unsupported_type",
                       f"Extension '.{ext}' rejected. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}.")

    limit = current_app.config["MAX_CONTENT_LENGTH"]
    data = file_storage.read(limit + 1)
    if not data:
        raise ApiError(422, "invalid_file", "Empty file.")
    if len(data) > limit:
        raise ApiError(413, "payload_too_large", f"File too large (max {limit} bytes).")
    if ext in _MAGIC and not data.startswith(_MAGIC[ext]):
        raise ApiError(415, "content_mismatch", f"Content does not match extension '.{ext}'.")
    if ext in _TEXT:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise ApiError(415, "content_mismatch", f"Content of '.{ext}' must be UTF-8 text.")
        if b"\x00" in data:
            raise ApiError(415, "content_mismatch", "Binary content rejected for a text type.")

    doc_id = str(uuid.uuid4())
    stored_name = f"{doc_id}.{ext}"
    path = safe_path(stored_name)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return {"id": doc_id, "original_filename": original, "stored_name": stored_name,
            "mime_type": ALLOWED_EXTENSIONS[ext], "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}
