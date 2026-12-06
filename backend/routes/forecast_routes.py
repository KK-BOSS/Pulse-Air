"""AQI forecast endpoints (CNN-GRU). All read-only."""
from flask import Blueprint, request

from services import forecast_service
from utils.responses import success

forecast_bp = Blueprint("forecast", __name__)


@forecast_bp.get("/forecast/predict")
def forecast_predict():
    """GET /api/forecast/predict[?sensor_id=] - AQI proxy forecast for +1, +3, +6 hours."""
    sensor_id = request.args.get("sensor_id")
    data = [forecast_service.forecast_sensor(sensor_id)] if sensor_id else forecast_service.forecast_all()
    return success(data)


@forecast_bp.get("/forecast/models")
def forecast_models():
    """GET /api/forecast/models - comparison of all models (train/validation/test metrics) and a test-set series."""
    return success(forecast_service.comparison())
