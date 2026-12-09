"""Registers all route blueprints under the /api prefix."""
from routes.air_quality_routes import air_quality_bp
from routes.aqi_routes import aqi_bp
from routes.fault_routes import fault_bp
from routes.forecast_routes import forecast_bp
from routes.health_routes import health_bp
from routes.ingestion_routes import ingestion_bp
from routes.processing_routes import processing_bp
from routes.sensor_routes import sensor_bp
from routes.fault_routes import fault_bp
from routes.forecast_routes import forecast_bp


def register_blueprints(app) -> None:
    for blueprint in (
        health_bp,
        sensor_bp,
        air_quality_bp,
        ingestion_bp,
        processing_bp,
        aqi_bp, fault_bp, forecast_bp,
    ):
        app.register_blueprint(blueprint, url_prefix="/api")
