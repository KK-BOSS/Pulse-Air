"""Pipeline stages 1 and 3: structural validation and range validation.

Both stages raise APIError, which the global error handler turns into a clean
JSON response. Stage 2 (sensor verification) lives in ingestion_service.
"""
from datetime import datetime, timedelta, timezone

from flask import current_app
from services import sensor_service
from utils.errors import APIError
from utils.validators import (
    READING_ID_PATTERN,
    SENSOR_ID_PATTERN,
    is_number,
    is_valid_id,
    parse_utc_timestamp,
    to_finite_float,
)

MEASUREMENT_FIELDS = ("pm25", "pm10", "co", "no2", "temperature", "humidity")

# Limits that mirror the CHECK constraints in the database. Per-sensor overrides
# may narrow or widen the default range, but never go beyond these.
# None means "no hard bound".
HARD_LIMITS = {
    "pm25": (0.0, None),
    "pm10": (0.0, None),
    "co": (0.0, None),
    "no2": (0.0, None),
    "temperature": (None, None),
    "humidity": (0.0, 100.0),
}


def validate_structure(payload) -> dict:
    """Stage 1. Check fields and types and return a clean dict ready for storage.

    The result has: reading_id, sensor_id, timestamp (naive UTC datetime)
    and the six measurements as floats. Every problem is reported at once.
    """
    if not isinstance(payload, dict):
        raise APIError("INVALID_JSON", "Request body must be a JSON object.", 400)

    errors = {}
    clean = {}

    # --- identifiers ---
    reading_id = payload.get("reading_id")
    if reading_id is None:
        errors["reading_id"] = "Required."
    elif not is_valid_id(reading_id, READING_ID_PATTERN):
        errors["reading_id"] = "Must be 1-64 characters: letters, digits, '.', '_', ':' or '-'."
    else:
        clean["reading_id"] = reading_id

    sensor_id = payload.get("sensor_id")
    if sensor_id is None:
        errors["sensor_id"] = "Required."
    elif not is_valid_id(sensor_id, SENSOR_ID_PATTERN):
        errors["sensor_id"] = "Must be 1-50 characters: letters, digits, '_' or '-'."
    else:
        clean["sensor_id"] = sensor_id

    # --- timestamp ---
    raw_timestamp = payload.get("timestamp")
    if raw_timestamp is None:
        errors["timestamp"] = "Required."
    else:
        try:
            timestamp = parse_utc_timestamp(raw_timestamp)
        except ValueError as exc:
            errors["timestamp"] = str(exc)
        else:
            latest_allowed = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
                seconds=current_app.config["MAX_FUTURE_SKEW_SECONDS"]
            )
            if timestamp > latest_allowed:
                errors["timestamp"] = "Timestamp is in the future."
            else:
                clean["timestamp"] = timestamp

    # --- measurements ---
    for field in MEASUREMENT_FIELDS:
        value = payload.get(field)
        if value is None:
            errors[field] = "Required."
            continue
        try:
            clean[field] = to_finite_float(value)
        except ValueError as exc:
            errors[field] = str(exc)

    if errors:
        raise APIError("VALIDATION_ERROR", "Invalid reading data.", 400, errors)
    return clean


def _valid_limit_pair(value) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(is_number(v) for v in value)
        and value[0] <= value[1]
    )


def effective_limits(sensor) -> dict:
    """Accepted (min, max) per measurement for this sensor.

    Start from the defaults in config, apply the sensor's own override if it has
    a well-formed one, then clamp to the hard limits the database enforces.
    """
    limits = {f: tuple(v) for f, v in current_app.config["MEASUREMENT_LIMITS"].items()}

    overrides = sensor.measurement_limits if isinstance(sensor.measurement_limits, dict) else {}
    for field, pair in overrides.items():
        if field in limits and _valid_limit_pair(pair):
            limits[field] = (float(pair[0]), float(pair[1]))

    for field, (hard_low, hard_high) in HARD_LIMITS.items():
        low, high = limits[field]
        if hard_low is not None:
            low = max(low, hard_low)
        if hard_high is not None:
            high = min(high, hard_high)
        limits[field] = (low, high)
    return limits


def validate_ranges(clean: dict, sensor) -> None:
    """Stage 3. Check every measurement against the sensor's accepted range."""
    errors = {}
    for field, (low, high) in effective_limits(sensor).items():
        if not low <= clean[field] <= high:
            errors[field] = f"Must be between {low:g} and {high:g}."
    if errors:
        raise APIError("OUT_OF_RANGE", "Reading is outside the accepted range.", 400, errors)
    

# ---------------------------------------------------------------------------
# Query-string validation for the read endpoints
# ---------------------------------------------------------------------------
def _int_param(args, name, default, low, high, errors):
    """Read an optional integer query parameter, recording a problem in `errors`."""
    raw = args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        errors[name] = "Must be an integer."
        return default
    if not low <= value <= high:
        errors[name] = f"Must be between {low} and {high}."
        return default
    return value


def validate_sensor_filter(raw):
    """Optional ?sensor_id= filter. Returns the ID, or None when the filter is absent."""
    if raw is None or raw == "":
        return None
    if not is_valid_id(raw, SENSOR_ID_PATTERN):
        raise APIError(
            "VALIDATION_ERROR", "Invalid query parameters.", 400,
            {"sensor_id": "Not a valid sensor ID."},
        )
    if sensor_service.get_sensor(raw) is None:
        raise APIError("SENSOR_NOT_FOUND", f"Sensor '{raw}' is not registered.", 404)
    return raw


def validate_history_query(args) -> dict:
    """Validate ?sensor_id, start_time, end_time, page, per_page and order."""
    errors = {}

    sensor_id = args.get("sensor_id") or None
    if sensor_id is not None and not is_valid_id(sensor_id, SENSOR_ID_PATTERN):
        errors["sensor_id"] = "Not a valid sensor ID."

    times = {}
    for key in ("start_time", "end_time"):
        times[key] = None
        raw = args.get(key)
        if raw:
            try:
                times[key] = parse_utc_timestamp(raw)
            except ValueError as exc:
                errors[key] = str(exc)
    if times["start_time"] and times["end_time"] and times["start_time"] > times["end_time"]:
        errors["start_time"] = "Must not be after end_time."

    page = _int_param(args, "page", 1, 1, 1_000_000, errors)
    per_page = _int_param(
        args, "per_page",
        current_app.config["DEFAULT_PAGE_SIZE"], 1, current_app.config["MAX_PAGE_SIZE"], errors,
    )

    order = (args.get("order") or "desc").lower()
    if order not in ("asc", "desc"):
        errors["order"] = "Must be 'asc' or 'desc'."

    if errors:
        raise APIError("VALIDATION_ERROR", "Invalid query parameters.", 400, errors)

    if sensor_id is not None and sensor_service.get_sensor(sensor_id) is None:
        raise APIError("SENSOR_NOT_FOUND", f"Sensor '{sensor_id}' is not registered.", 404)

    return {
        "sensor_id": sensor_id,
        "start_time": times["start_time"],
        "end_time": times["end_time"],
        "page": page,
        "per_page": per_page,
        "order": order,
    }