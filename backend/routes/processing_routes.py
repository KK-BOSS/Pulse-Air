"""Endpoints for processed (filtered) readings. Raw endpoints are unchanged."""
from flask import Blueprint, request

from services import preprocessing_service, processed_reading_service
from services.validation_service import validate_history_query, validate_sensor_filter
from utils.errors import APIError
from utils.responses import success

processing_bp = Blueprint("processing", __name__)

MAX_BATCH_SIZE = 5000


def _validate_quality_status(raw):
    if raw is None or raw == "":
        return None
    if raw not in processed_reading_service.QUALITY_STATUSES:
        raise APIError(
            "VALIDATION_ERROR", "Invalid query parameters.", 400,
            {"quality_status": "Must be one of: "
             + ", ".join(processed_reading_service.QUALITY_STATUSES) + "."},
        )
    return raw


@processing_bp.post("/processing/run")
def run_processing():
    """POST /api/processing/run - filter all unprocessed raw readings.

    Optional JSON body: {"sensor_id": "SIM-001", "batch_size": 500}
    Raw readings are only read, never changed.
    """
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        raise APIError("VALIDATION_ERROR", "Body must be a JSON object.", 400)

    sensor_id = validate_sensor_filter(body.get("sensor_id"))
    batch_size = body.get("batch_size")
    if batch_size is not None:
        if (isinstance(batch_size, bool) or not isinstance(batch_size, int)
                or not 1 <= batch_size <= MAX_BATCH_SIZE):
            raise APIError(
                "VALIDATION_ERROR", "Invalid request body.", 400,
                {"batch_size": f"Must be an integer between 1 and {MAX_BATCH_SIZE}."},
            )

    summary = preprocessing_service.run_until_done(sensor_id, batch_size)
    if summary["errors"]:
        message = "Preprocessing finished with errors for: " + ", ".join(sorted(summary["errors"]))
    elif summary["total_processed"] + summary["total_late_arrival"] == 0:
        message = "Nothing to process."
    else:
        message = f"Processed {summary['total_processed']} reading(s)."
    return success(summary, message)


@processing_bp.get("/processing/readings")
def processed_history():
    """GET /api/processing/readings - paginated raw-versus-filtered readings.

    Same query parameters as /api/air-quality/history, plus quality_status
    (good, suspect, degraded or poor).
    """
    params = validate_history_query(request.args)
    quality_status = _validate_quality_status(request.args.get("quality_status"))
    page = processed_reading_service.get_processed_history(
        **params, quality_status=quality_status)
    meta = {"page": page.page, "per_page": page.per_page, "total": page.total,
            "pages": page.pages, "order": params["order"]}
    return success([r.to_dict() for r in page.items],
                   f"{len(page.items)} processed reading(s) found.", meta=meta)


@processing_bp.get("/processing/current")
def processed_current():
    """GET /api/processing/current - newest processed reading of each sensor."""
    sensor_id = validate_sensor_filter(request.args.get("sensor_id"))
    rows = processed_reading_service.get_latest_processed_per_sensor(sensor_id)
    message = (f"Latest processed readings from {len(rows)} sensor(s)."
               if rows else "No processed readings available yet.")
    return success([r.to_dict() for r in rows], message)


@processing_bp.get("/processing/stats")
def processing_stats():
    """GET /api/processing/stats - how far preprocessing has got."""
    sensor_id = validate_sensor_filter(request.args.get("sensor_id"))
    return success(processed_reading_service.get_processing_stats(sensor_id),
                   "Preprocessing statistics.")