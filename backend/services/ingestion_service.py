"""The ingestion pipeline.

    validate structure -> verify sensor -> validate ranges
        -> detect duplicates -> store raw reading

Any stage that rejects a reading raises APIError. The rejection is recorded in
`ingestion_rejections` (so statistics survive a restart) and then re-raised so
the API can answer the sender.

Raw readings are append-only: this module only ever inserts them.
"""
from flask import current_app
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.db import db
from models import AirQualityReading, IngestionRejection
from services import sensor_service, validation_service
from utils.errors import APIError


def ingest_reading(payload) -> AirQualityReading:
    """Run one incoming reading through the whole pipeline and return the stored row."""
    try:
        clean = validation_service.validate_structure(payload)  # stage 1
        sensor = _verify_sensor(clean["sensor_id"])             # stage 2
        validation_service.validate_ranges(clean, sensor)       # stage 3
        _reject_duplicates(clean)                               # stage 4
        return _store(clean)                                    # stage 5
    except APIError as exc:
        _record_rejection(payload, exc)
        raise


def _verify_sensor(sensor_id: str):
    sensor = sensor_service.get_sensor(sensor_id)
    if sensor is None:
        raise APIError(
            "SENSOR_NOT_FOUND",
            f"Sensor '{sensor_id}' is not registered. Register it first.",
            404,
        )
    return sensor


def _reject_duplicates(clean: dict) -> None:
    if AirQualityReading.query.filter_by(reading_id=clean["reading_id"]).first():
        raise APIError(
            "DUPLICATE_READING",
            f"Reading '{clean['reading_id']}' was already received.",
            409,
        )
    if AirQualityReading.query.filter_by(
        sensor_id=clean["sensor_id"], timestamp=clean["timestamp"]
    ).first():
        raise APIError(
            "DUPLICATE_TIMESTAMP",
            f"Sensor '{clean['sensor_id']}' already has a reading for that timestamp.",
            409,
        )


def _store(clean: dict) -> AirQualityReading:
    reading = AirQualityReading(**clean)
    db.session.add(reading)
    try:
        db.session.commit()
    except IntegrityError:
        # Another request may have inserted the same reading between our check
        # and our insert. Roll back and report the precise duplicate if that is the cause.
        db.session.rollback()
        _reject_duplicates(clean)
        current_app.logger.exception("Unexpected integrity error while storing a reading")
        raise APIError("STORAGE_ERROR", "The reading could not be stored.", 500)
    return reading


def _short_text(payload, key: str):
    """The claimed value of a field if it is a string, cut to 64 characters."""
    value = payload.get(key) if isinstance(payload, dict) else None
    return value[:64] if isinstance(value, str) else None


def _record_rejection(payload, exc: APIError) -> None:
    """Write one row to the rejection log. A failure here must never hide the real error."""
    message = exc.message
    if exc.details:
        message += " Fields: " + ", ".join(sorted(exc.details))
    try:
        db.session.rollback()
        db.session.add(
            IngestionRejection(
                sensor_id=_short_text(payload, "sensor_id"),
                reading_id=_short_text(payload, "reading_id"),
                error_code=exc.code,
                message=message[:255],
            )
        )
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not record a rejected reading")
        