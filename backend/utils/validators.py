"""Input validation helpers. Pure functions: no database access."""
import math
import re
from datetime import datetime, timezone

from utils.errors import APIError

SENSOR_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,50}")
READING_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,64}")
ALLOWED_STATUSES = {"active", "inactive", "maintenance"}


def is_number(value) -> bool:
    """True for real int/float values. bool is excluded (True would otherwise count as 1)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def to_finite_float(value) -> float:
    """Convert a JSON number to a float, rejecting NaN, infinity and absurdly large values."""
    if not is_number(value):
        raise ValueError("Must be a number.")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError("Number is too large.")
    if not math.isfinite(number):
        raise ValueError("Must be a finite number (NaN and infinity are not allowed).")
    return number


def is_valid_id(value, pattern) -> bool:
    """True if value is a string that matches the whole pattern."""
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def parse_utc_timestamp(value) -> datetime:
    """Parse an ISO-8601 string that includes a timezone.

    Returns a naive datetime in UTC, which is how timestamps are stored.
    Raises ValueError with a readable message if the value is unusable.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Must be an ISO-8601 date-time string, e.g. 2026-11-22T08:15:00Z.")
    text = value.strip()
    if text[-1] in "Zz":
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("Not a valid ISO-8601 date-time, e.g. 2026-11-22T08:15:00Z.")
    if parsed.tzinfo is None:
        raise ValueError("Must include a timezone, e.g. 'Z' or '+00:00'.")
    try:
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    except (OverflowError, ValueError):
        raise ValueError("Date is out of the supported range.")


def validate_sensor_payload(payload) -> dict:
    """Validate the body of POST /api/sensors."""
    if not isinstance(payload, dict):
        raise APIError("INVALID_JSON", "Request body must be a JSON object.", 400)

    errors = {}

    sensor_id = payload.get("sensor_id")
    sensor_id = sensor_id.strip() if isinstance(sensor_id, str) else sensor_id
    if not is_valid_id(sensor_id, SENSOR_ID_PATTERN):
        errors["sensor_id"] = "Required. Letters, digits, '_' or '-' only, up to 50 characters."

    location = payload.get("location")
    if not isinstance(location, str) or not location.strip() or len(location.strip()) > 120:
        errors["location"] = "Required. Non-empty text, up to 120 characters."

    status = payload.get("status", "active")
    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        errors["status"] = f"Must be one of: {', '.join(sorted(ALLOWED_STATUSES))}."

    if errors:
        raise APIError("VALIDATION_ERROR", "Invalid request data.", 400, errors)

    return {"sensor_id": sensor_id, "location": location.strip(), "status": status}