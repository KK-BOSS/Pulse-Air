"""AQI endpoints (all under /api/aqi)."""
# ---- helper imports: the same modules routes/processing_routes.py uses ----
from flask import Blueprint, request
from services.validation_service import validate_history_query, validate_sensor_filter
from utils.responses import error, success
# ----------------------------------------------------------------------------
from aqi.aqi_categories import all_categories
from aqi.breakpoints import load_breakpoints
from services import aqi_query_service as queries
from services import aqi_service

aqi_bp = Blueprint("aqi", __name__)     # registered under /api, like the other blueprints


@aqi_bp.get("/aqi/current")
def current():
    sensor_id = validate_sensor_filter(request.args.get("sensor_id"))
    return success(queries.get_current_aqi(sensor_id), message="Current AQI")


@aqi_bp.get("/aqi/history")
def history():
    params = validate_history_query(request.args)
    try:
        items, meta = queries.get_aqi_history(
            params, status=request.args.get("status"),
            resolution=request.args.get("resolution", "raw"))
    except ValueError as exc:
        return error("validation_error", str(exc), 400)
    return success(items, message="AQI history", meta=meta)


@aqi_bp.get("/aqi/details/<sensor_id>")
def details(sensor_id):
    sensor_id = validate_sensor_filter(sensor_id)
    data = queries.get_aqi_details(sensor_id)
    if data is None:
        return error("not_found", f"No AQI has been calculated for {sensor_id} yet", 404)
    return success(data, message="AQI details")


@aqi_bp.get("/aqi/categories")
def categories():
    table = load_breakpoints()
    return success({"categories": all_categories(table),
                    "source": table.source.get("name"),
                    "verified": table.verified}, message="AQI categories")


@aqi_bp.get("/aqi/stats")
def stats():
    sensor_id = validate_sensor_filter(request.args.get("sensor_id"))
    return success(queries.get_aqi_stats(sensor_id), message="AQI statistics")


@aqi_bp.post("/aqi/calculate")
def calculate():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return error("validation_error", "Request body must be a JSON object", 400)
    sensor_id = body.get("sensor_id")
    batch_size = body.get("batch_size")
    if batch_size is not None and (isinstance(batch_size, bool) or not isinstance(batch_size, int)
                                   or not 1 <= batch_size <= 5000):
        return error("validation_error", "batch_size must be an integer between 1 and 5000", 400)
    try:
        summary = aqi_service.run_until_done(sensor_id, batch_size)
    except LookupError as exc:
        return error("not_found", str(exc), 404)
    message = (f"Calculated {summary['calculated']} AQI record(s)"
               + (f"; errors for {', '.join(summary['errors'])}" if summary["errors"] else ""))
    return success(summary, message=message)