"""Input validation for incoming API payloads."""
import re
import math
from datetime import datetime, timezone

from utils.errors import APIError

SENSOR_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
ALLOWED_STATUSES = {"active", "inactive", "maintenance"}

# field -> (min, max)
READING_RANGES = {
    "pm25": (0, 1000),         # ug/m3
    "pm10": (0, 2000),         # ug/m3
    "co": (0, 100),            # mg/m3
    "no2": (0, 2000),          # ug/m3
    "temperature": (-50, 100), # deg C
    "humidity": (0, 100),      # %
}

MAX_HISTORY_LIMIT = 1000
DEFAULT_HISTORY_LIMIT = 100


def _fail(errors: dict):
    raise APIError("VALIDATION_ERROR", "Invalid request data.", 400, errors)


def _require_json_object(payload):
    if not isinstance(payload, dict):
        raise APIError(
            "INVALID_JSON", "Request body must be a JSON object.", 400
        )


def parse_timestamp(value) -> datetime:
    """Parse an ISO-8601 string into a naive UTC datetime (how we store it)."""
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def validate_sensor_payload(payload) -> dict:
    _require_json_object(payload)
    errors = {}

    sensor_id = payload.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID_PATTERN.match(sensor_id.strip()):
        errors["sensor_id"] = (
            "Required. Letters, digits, '_' or '-' only, up to 50 characters."
        )

    location = payload.get("location")
    if not isinstance(location, str) or not location.strip() or len(location.strip()) > 120:
        errors["location"] = "Required. Non-empty text, up to 120 characters."

    status = payload.get("status", "active")
    if status not in ALLOWED_STATUSES:
        errors["status"] = f"Must be one of: {', '.join(sorted(ALLOWED_STATUSES))}."

    if errors:
        _fail(errors)

    return {
        "sensor_id": sensor_id.strip(),
        "location": location.strip(),
        "status": status,
    }


def validate_reading_payload(payload) -> dict:
    _require_json_object(payload)
    errors = {}
    clean = {}

    sensor_id = payload.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID_PATTERN.match(sensor_id.strip()):
        errors["sensor_id"] = "Required. A valid sensor ID."
    else:
        clean["sensor_id"] = sensor_id.strip()

    for field, (low, high) in READING_RANGES.items():
        value = payload.get(field)
        # bool is a subclass of int in Python, so exclude it explicitly
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors[field] = "Required. Must be a number."
        elif not (low <= value <= high):
            errors[field] = f"Must be between {low} and {high}."
        else:
            clean[field] = float(value)

    if payload.get("timestamp") is not None:
        try:
            clean["timestamp"] = parse_timestamp(payload["timestamp"])
        except ValueError:
            errors["timestamp"] = "Must be a valid ISO-8601 date-time."

    if errors:
        _fail(errors)
    return clean


def validate_history_params(args) -> dict:
    """Validate query-string parameters for the history endpoint."""
    errors = {}
    params = {"sensor_id": None, "limit": DEFAULT_HISTORY_LIMIT, "start": None, "end": None}

    sensor_id = args.get("sensor_id")
    if sensor_id:
        params["sensor_id"] = sensor_id.strip()

    raw_limit = args.get("limit")
    if raw_limit is not None:
        try:
            limit = int(raw_limit)
            if not (1 <= limit <= MAX_HISTORY_LIMIT):
                raise ValueError
            params["limit"] = limit
        except ValueError:
            errors["limit"] = f"Must be an integer between 1 and {MAX_HISTORY_LIMIT}."

    for key in ("start", "end"):
        if args.get(key):
            try:
                params[key] = parse_timestamp(args[key])
            except ValueError:
                errors[key] = "Must be a valid ISO-8601 date-time."

    if errors:
        _fail(errors)
    return params


# ---------------------------------------------------------------------------
# Low-level checks used by services/validation_service.py (Task 2).
# They are pure functions: they raise ValueError and know nothing about Flask.
# ---------------------------------------------------------------------------
READING_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,64}")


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