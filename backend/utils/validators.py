"""Input validation for incoming API payloads."""
import re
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
