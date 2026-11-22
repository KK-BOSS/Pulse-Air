"""Read-side queries for raw air quality readings.

Writing readings is done only by services/ingestion_service.py.
"""
from sqlalchemy import func

from database.db import db
from models import AirQualityReading


def get_latest_per_sensor(sensor_id: str | None = None) -> list[AirQualityReading]:
    """The most recent reading of every sensor that has one (or of just one sensor).

    Sensors that have never sent a reading are not included.
    """
    newest = db.session.query(
        AirQualityReading.sensor_id.label("sensor_id"),
        func.max(AirQualityReading.timestamp).label("max_timestamp"),
    )
    if sensor_id:
        newest = newest.filter(AirQualityReading.sensor_id == sensor_id)
    newest = newest.group_by(AirQualityReading.sensor_id).subquery()

    # (sensor_id, timestamp) is unique, so this returns exactly one row per sensor.
    return (
        AirQualityReading.query.join(
            newest,
            (AirQualityReading.sensor_id == newest.c.sensor_id)
            & (AirQualityReading.timestamp == newest.c.max_timestamp),
        )
        .order_by(AirQualityReading.sensor_id)
        .all()
    )


def get_history(sensor_id=None, start_time=None, end_time=None,
                page=1, per_page=50, order="desc"):
    """A page of readings. Returns a Flask-SQLAlchemy Pagination object.

    The time window is inclusive at both ends. A page beyond the last one
    returns no items instead of raising an error.
    """
    query = AirQualityReading.query
    if sensor_id:
        query = query.filter(AirQualityReading.sensor_id == sensor_id)
    if start_time:
        query = query.filter(AirQualityReading.timestamp >= start_time)
    if end_time:
        query = query.filter(AirQualityReading.timestamp <= end_time)

    if order == "asc":
        ordering = (AirQualityReading.timestamp.asc(), AirQualityReading.id.asc())
    else:
        ordering = (AirQualityReading.timestamp.desc(), AirQualityReading.id.desc())

    return query.order_by(*ordering).paginate(page=page, per_page=per_page, error_out=False)