"""Business logic and database access for sensors."""
from datetime import datetime, timezone

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from database.db import db, to_iso
from models import AirQualityReading, Sensor
from utils.errors import APIError


def list_sensors() -> list[Sensor]:
    return Sensor.query.order_by(Sensor.created_at.asc()).all()


def get_sensor(sensor_id: str) -> Sensor | None:
    return Sensor.query.filter_by(sensor_id=sensor_id).first()


def create_sensor(data: dict) -> Sensor:
    if get_sensor(data["sensor_id"]):
        raise APIError(
            "SENSOR_EXISTS",
            f"Sensor '{data['sensor_id']}' is already registered.",
            409,
        )
    sensor = Sensor(**data)
    db.session.add(sensor)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise APIError(
            "SENSOR_EXISTS",
            f"Sensor '{data['sensor_id']}' is already registered.",
            409,
        )
    return sensor


def connectivity_status(last_received_at: datetime | None) -> str:
    """online / delayed / offline / no-data, based on when the SERVER last heard from the sensor.

    The server's clock is used (not the sensor's timestamp), so a sensor with a wrong
    clock, or one sending buffered old data, is still correctly seen as alive.
    """
    if last_received_at is None:
        return "no-data"
    age = (datetime.now(timezone.utc).replace(tzinfo=None) - last_received_at).total_seconds()
    if age <= current_app.config["ONLINE_WITHIN_SECONDS"]:
        return "online"
    if age <= current_app.config["DELAYED_WITHIN_SECONDS"]:
        return "delayed"
    return "offline"


def sensors_with_status() -> list[dict]:
    """Every sensor with its reading count, last reading times and connectivity.

    One grouped query is used for all sensors (not one query per sensor).
    """
    rows = (
        db.session.query(
            AirQualityReading.sensor_id,
            func.count(AirQualityReading.id).label("readings_count"),
            func.max(AirQualityReading.timestamp).label("last_reading_at"),
            func.max(AirQualityReading.received_at).label("last_received_at"),
        )
        .group_by(AirQualityReading.sensor_id)
        .all()
    )
    summary = {row.sensor_id: row for row in rows}

    result = []
    for sensor in list_sensors():
        row = summary.get(sensor.sensor_id)
        data = sensor.to_dict()
        data["readings_count"] = row.readings_count if row else 0
        data["last_reading_at"] = to_iso(row.last_reading_at) if row else None
        data["last_received_at"] = to_iso(row.last_received_at) if row else None
        data["connectivity"] = connectivity_status(row.last_received_at if row else None)
        result.append(data)
    return result