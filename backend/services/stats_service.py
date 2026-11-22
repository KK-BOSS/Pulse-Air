"""Ingestion statistics."""
from sqlalchemy import func

from database.db import db, to_iso
from models import AirQualityReading, IngestionRejection, Sensor


def get_ingestion_stats() -> dict:
    """Counts for the whole pipeline.

    Stored readings are counted from the readings table and rejections from the
    rejection log, so every number survives a server restart.
    """
    stored = db.session.query(func.count(AirQualityReading.id)).scalar() or 0
    rejected = db.session.query(func.count(IngestionRejection.id)).scalar() or 0
    registered = db.session.query(func.count(Sensor.id)).scalar() or 0

    latest_ingestion = db.session.query(func.max(AirQualityReading.received_at)).scalar()
    latest_reading = db.session.query(func.max(AirQualityReading.timestamp)).scalar()
    latest_rejection = db.session.query(func.max(IngestionRejection.received_at)).scalar()

    by_reason = dict(
        db.session.query(IngestionRejection.error_code, func.count(IngestionRejection.id))
        .group_by(IngestionRejection.error_code)
        .all()
    )

    return {
        "total_received": stored + rejected,
        "stored": stored,
        "rejected": rejected,
        "rejected_by_reason": by_reason,
        "registered_sensors": registered,
        "latest_ingestion_at": to_iso(latest_ingestion),  # when the server last stored a reading
        "latest_reading_at": to_iso(latest_reading),      # newest measurement timestamp
        "latest_rejection_at": to_iso(latest_rejection),
    }