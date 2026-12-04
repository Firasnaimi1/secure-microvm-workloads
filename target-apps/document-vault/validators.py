import re

from common.errors import ApiError
from config import CLASSIFICATIONS

_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def valid_doc_id(doc_id: str) -> bool:
    return bool(_ID.match(doc_id))


def validate_metadata(form, default_title: str) -> dict:
    errors = {}
    title = (form.get("title") or default_title).strip()
    if not title or len(title) > 120:
        errors["title"] = "1 à 120 caractères"
    classification = (form.get("classification") or "interne").strip().lower()
    if classification not in CLASSIFICATIONS:
        errors["classification"] = f"valeurs possibles : {', '.join(CLASSIFICATIONS)}"
    owner = (form.get("owner") or "").strip() or None
    if owner and len(owner) > 80:
        errors["owner"] = "80 caractères maximum"
    if errors:
        raise ApiError(422, "validation_error", "Métadonnées invalides.", details=errors)
    return {"title": title, "classification": classification, "owner": owner}
