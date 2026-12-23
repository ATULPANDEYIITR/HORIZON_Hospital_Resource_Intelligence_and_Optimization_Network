"""Input validation and domain normalization for HORIZON."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any


MAX_QUANTITY = 10_000_000
_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,31}$")
_RESOURCE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class ValidationError(ValueError):
    """Raised when an API payload does not satisfy the domain contract."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id() -> str:
    return str(uuid.uuid4())


def _keys(payload: dict[str, Any], required: set[str], optional: set[str] | None = None) -> None:
    optional = optional or set()
    missing = required - payload.keys()
    extra = payload.keys() - required - optional
    if missing:
        raise ValidationError(f"Missing required field(s): {', '.join(sorted(missing))}.")
    if extra:
        raise ValidationError(f"Unknown field(s): {', '.join(sorted(extra))}.")


def _string(value: Any, field: str, minimum: int, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise ValidationError(f"{field} must contain between {minimum} and {maximum} characters.")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValidationError(f"{field} must not contain control characters.")
    return value


def _integer(value: Any, field: str, minimum: int, maximum: int) -> int:
    # bool is a subclass of int in Python, so require the exact type.
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValidationError(f"{field} must be an integer between {minimum} and {maximum}.")
    return value


def resource_type(value: Any) -> str:
    normalized = _string(value, "resource_type", 1, 64).lower()
    if not _RESOURCE_RE.fullmatch(normalized):
        raise ValidationError("resource_type must start with a letter and contain only lowercase letters, digits, and underscores.")
    return normalized


def hospital_payload(payload: Any) -> dict[str, str]:
    if not isinstance(payload, dict):
        raise ValidationError("The request body must be a JSON object.")
    _keys(payload, {"code", "name", "region"})
    code = _string(payload["code"], "code", 2, 32).upper()
    if not _CODE_RE.fullmatch(code):
        raise ValidationError("code must contain 2-32 letters, digits, or hyphens and start with a letter or digit.")
    return {
        "id": new_id(),
        "code": code,
        "name": _string(payload["name"], "name", 2, 120),
        "region": _string(payload["region"], "region", 2, 80),
        "created_at": utc_now(),
    }


def inventory_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("The request body must be a JSON object.")
    _keys(payload, {"quantity"}, {"reserved", "min_reserve", "unit"})
    quantity = _integer(payload["quantity"], "quantity", 0, MAX_QUANTITY)
    reserved = _integer(payload.get("reserved", 0), "reserved", 0, MAX_QUANTITY)
    min_reserve = _integer(payload.get("min_reserve", 0), "min_reserve", 0, MAX_QUANTITY)
    if reserved + min_reserve > quantity:
        raise ValidationError("quantity must be at least reserved plus min_reserve.")
    unit = _string(payload.get("unit", "units"), "unit", 1, 24).lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", unit):
        raise ValidationError("unit must start with a letter and contain only lowercase letters, digits, hyphens, or underscores.")
    return {"quantity": quantity, "reserved": reserved, "min_reserve": min_reserve, "unit": unit}


def demand_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("The request body must be a JSON object.")
    _keys(payload, {"hospital_id", "resource_type", "quantity"}, {"priority", "unit"})
    hospital_id = _string(payload["hospital_id"], "hospital_id", 1, 64)
    quantity = _integer(payload["quantity"], "quantity", 1, MAX_QUANTITY)
    priority = _integer(payload.get("priority", 3), "priority", 1, 5)
    unit = _string(payload.get("unit", "units"), "unit", 1, 24).lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", unit):
        raise ValidationError("unit must start with a letter and contain only lowercase letters, digits, hyphens, or underscores.")
    return {
        "id": new_id(),
        "hospital_id": hospital_id,
        "resource_type": resource_type(payload["resource_type"]),
        "quantity": quantity,
        "priority": priority,
        "unit": unit,
        "status": "open",
        "created_at": utc_now(),
    }


def close_demand_payload(payload: Any) -> dict[str, str]:
    if not isinstance(payload, dict):
        raise ValidationError("The request body must be a JSON object.")
    _keys(payload, {"status"})
    if payload["status"] != "closed":
        raise ValidationError("The only supported demand status change is to 'closed'.")
    return {"status": "closed"}
