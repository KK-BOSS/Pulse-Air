"""Business logic and database access for air quality readings."""
from database.db import db
from models import AirQualityReading
from services.sensor_service import get_sensor
from utils.errors import APIError


def create_reading(data: dict) -> AirQualityReading:
    if not get_sensor(data["sensor_id"]):
        raise APIError(
            "SENSOR_NOT_FOUND",
            f"Sensor '{data['sensor_id']}' is not registered. Register it first.",
            404,
        )
    reading = AirQualityReading(**data)
    db.session.add(reading)
    db.session.commit()
    return reading


def get_latest_reading(sensor_id: str | None = None) -> AirQualityReading | None:
    query = AirQualityReading.query
    if sensor_id:
        query = query.filter_by(sensor_id=sensor_id)
    return query.order_by(AirQualityReading.timestamp.desc(), AirQualityReading.id.desc()).first()


def get_history(sensor_id=None, limit=100, start=None, end=None) -> list[AirQualityReading]:
    query = AirQualityReading.query
    if sensor_id:
        query = query.filter_by(sensor_id=sensor_id)
    if start:
        query = query.filter(AirQualityReading.timestamp >= start)
    if end:
        query = query.filter(AirQualityReading.timestamp <= end)
    rows = (
        query.order_by(AirQualityReading.timestamp.desc(), AirQualityReading.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))  # oldest first, which is what charts expect