"""Citizen data validation."""
import re
from datetime import date

from common.errors import ApiError

REQUIRED = ("national_id", "first_name", "last_name", "birth_date")
OPTIONAL = ("email", "phone", "address", "city")
_NATIONAL_ID = re.compile(r"^[A-Z]{1,2}\d{5,6}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^\+?[0-9 .-]{6,20}$")
_MAX_LEN = {"first_name": 80, "last_name": 80, "email": 120, "address": 200, "city": 80}


def validate_citizen(payload: dict, partial: bool = False) -> dict:
    errors: dict[str, str] = {}
    allowed = set(REQUIRED) | set(OPTIONAL)
    for key in payload:
        if key not in allowed:
            errors[key] = "unknown field"

    clean: dict = {}
    for field in REQUIRED + OPTIONAL:
        if field not in payload:
            if not partial and field in REQUIRED:
                errors[field] = "required field"
            continue
        value = payload[field]
        if value is None and field in OPTIONAL:
            clean[field] = None
            continue
        if not isinstance(value, str) or not value.strip():
            errors[field] = "non-empty string expected"
            continue
        value = value.strip()
        if len(value) > _MAX_LEN.get(field, 200):
            errors[field] = f"maximum length {_MAX_LEN.get(field, 200)}"
        elif field == "national_id":
            value = value.upper()
            if not _NATIONAL_ID.match(value):
                errors[field] = "expected format: 1-2 letters + 5-6 digits (e.g. AB123456)"
        elif field == "birth_date":
            try:
                if date.fromisoformat(value) > date.today():
                    errors[field] = "date in the future"
            except ValueError:
                errors[field] = "expected format: YYYY-MM-DD"
        elif field == "email" and not _EMAIL.match(value):
            errors[field] = "invalid email address"
        elif field == "phone" and not _PHONE.match(value):
            errors[field] = "invalid phone number"
        if field not in errors:
            clean[field] = value

    if partial and not payload and not errors:
        errors["_body"] = "no fields to update"
    if errors:
        raise ApiError(422, "validation_error", "Invalid data.", details=errors)
    return clean
