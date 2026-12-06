"""Fault and anomaly detection endpoints (VAE + rules). All read-only."""
from flask import Blueprint, request

from services import fault_service
from utils.errors import APIError
from utils.responses import success

fault_bp = Blueprint("faults", __name__)


@fault_bp.get("/faults/status")
def faults_status():
    """GET /api/faults/status[?sensor_id=] - current status of every sensor (or one)."""
    sensor_id = request.args.get("sensor_id")
    data = [fault_service.analyse_sensor(sensor_id)] if sensor_id else fault_service.analyse_all()
    return success(data)


@fault_bp.get("/faults/history")
def faults_history():
    """GET /api/faults/history?sensor_id=&hours=72 - one status per hour for the last `hours` hours."""
    sensor_id = request.args.get("sensor_id")
    if not sensor_id:
        raise APIError("VALIDATION_ERROR", "Invalid query parameters.", 400, {"sensor_id": "Required."})
    try:
        hours = int(request.args.get("hours", 72))
    except ValueError:
        raise APIError("VALIDATION_ERROR", "Invalid query parameters.", 400, {"hours": "Must be a whole number."})
    if not 1 <= hours <= fault_service.MAX_HISTORY_HOURS:
        raise APIError("VALIDATION_ERROR", "Invalid query parameters.", 400,
                       {"hours": f"Must be between 1 and {fault_service.MAX_HISTORY_HOURS}."})
    return success(fault_service.history(sensor_id, hours))


@fault_bp.get("/faults/model")
def faults_model():
    """GET /api/faults/model - what the detector is, how it was trained, thresholds and rules."""
    return success(fault_service.model_info())


@fault_bp.get("/faults/evaluation")
def faults_evaluation():
    """GET /api/faults/evaluation - correlation table and test results written by scripts/train_vae.py."""
    return success(fault_service.evaluation())


@fault_bp.get("/anomalies/summary")
def anomalies_summary():
    """GET /api/anomalies/summary - counts of sensors per status, for the dashboard header."""
    rows = fault_service.analyse_all()
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return success({"sensors": len(rows), "counts": counts})
