"""Registers all route blueprints under the /api prefix."""
from routes.air_quality_routes import air_quality_bp
from routes.health_routes import health_bp
from routes.ingestion_routes import ingestion_bp
from routes.processing_routes import processing_bp
from routes.sensor_routes import sensor_bp
from routes.processing_routes import processing_bp
# and add processing_bp to the tuple in register_blueprints

def register_blueprints(app) -> None:
    for blueprint in (health_bp, sensor_bp, air_quality_bp, ingestion_bp, processing_bp):
        app.register_blueprint(blueprint, url_prefix="/api")