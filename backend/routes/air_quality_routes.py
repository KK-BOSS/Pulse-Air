"""Air quality ingestion and query endpoints."""
from flask import Blueprint, request

from services import ingestion_service, reading_service
from services.validation_service import validate_history_query, validate_sensor_filter
from utils.responses import success

air_quality_bp = Blueprint("air_quality", __name__)


@air_quality_bp.post("/sensor/data")
def ingest_reading():
    """POST /api/sensor/data - run one reading through the ingestion pipeline."""
    reading = ingestion_service.ingest_reading(request.get_json(silent=True))
    return success(reading.to_dict(), "Reading stored.", 201)


@air_quality_bp.get("/air-quality/current")
def current_readings():
    """GET /api/air-quality/current - latest reading of each sensor (optional ?sensor_id=)."""
    sensor_id = validate_sensor_filter(request.args.get("sensor_id"))
    readings = reading_service.get_latest_per_sensor(sensor_id)
    message = (
        f"Latest readings from {len(readings)} sensor(s)."
        if readings
        else "No readings available yet."
    )
    return success([r.to_dict() for r in readings], message)


@air_quality_bp.get("/air-quality/history")
def history():
    """GET /api/air-quality/history - paginated readings.

    Query parameters (all optional): sensor_id, start_time, end_time (ISO-8601 with
    a timezone, use Z), page (default 1), per_page (default 50, max 500),
    order (desc = newest first, the default, or asc).
    """
    params = validate_history_query(request.args)
    page = reading_service.get_history(**params)
    meta = {
        "page": page.page,
        "per_page": page.per_page,
        "total": page.total,
        "pages": page.pages,
        "order": params["order"],
    }
    return success(
        [r.to_dict() for r in page.items], f"{len(page.items)} reading(s) found.", meta=meta
    )