"""Air quality ingestion and query endpoints."""
from flask import Blueprint, request

from services import reading_service
from utils.responses import success
from utils.validators import validate_history_params, validate_reading_payload

air_quality_bp = Blueprint("air_quality", __name__)


@air_quality_bp.post("/sensor/data")
def ingest_reading():
    """POST /api/sensor/data - receive and store one reading."""
    data = validate_reading_payload(request.get_json(silent=True))
    reading = reading_service.create_reading(data)
    return success(reading.to_dict(), "Reading stored.", 201)


@air_quality_bp.get("/air-quality/current")
def current_reading():
    """GET /api/air-quality/current - the latest reading (optional ?sensor_id=)."""
    sensor_id = request.args.get("sensor_id")
    reading = reading_service.get_latest_reading(sensor_id)
    if reading is None:
        # An empty database is a normal state, not an error.
        return success(None, "No readings available yet.")
    return success(reading.to_dict(), "Latest reading.")


@air_quality_bp.get("/air-quality/history")
def history():
    """GET /api/air-quality/history - past readings, oldest first.

    Optional query params: sensor_id, limit (1-1000, default 100), start, end (ISO-8601).
    """
    params = validate_history_params(request.args)
    rows = reading_service.get_history(**params)
    return success([r.to_dict() for r in rows], f"{len(rows)} reading(s) found.")
