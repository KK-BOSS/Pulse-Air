"""Business logic and database access for sensors."""
from sqlalchemy.exc import IntegrityError

from database.db import db
from models import Sensor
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