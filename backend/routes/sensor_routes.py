"""Sensor registration and listing endpoints."""
from flask import Blueprint, request

from services import sensor_service
from utils.responses import success
from utils.validators import validate_sensor_payload

sensor_bp = Blueprint("sensors", __name__)


@sensor_bp.get("/sensors")
def get_sensors():
    """GET /api/sensors - all sensors with reading counts and connectivity."""
    sensors = sensor_service.sensors_with_status()
    return success(sensors, f"{len(sensors)} sensor(s) found.")


@sensor_bp.post("/sensors")
def register_sensor():
    """POST /api/sensors - register a new sensor."""
    data = validate_sensor_payload(request.get_json(silent=True))
    sensor = sensor_service.create_sensor(data)
    return success(sensor.to_dict(), "Sensor registered.", 201)