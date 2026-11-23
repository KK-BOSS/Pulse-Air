"""ProcessedReading: filtered values for one raw reading, stored separately.

The raw table is never written to by preprocessing. Each processed row points
to exactly one raw row (unique foreign key), so a reading can't be processed
twice, and the raw values are copied here only so charts can show raw and
filtered side by side.
"""
from database.db import db, utc_now

QUALITY_STATUSES = ("good", "suspect", "degraded", "poor")


class ProcessedReading(db.Model):
    __tablename__ = "processed_readings"

    id = db.Column(db.Integer, primary_key=True)

    # link to the untouched raw row (one-to-one)
    raw_reading_id = db.Column(
        db.Integer,
        db.ForeignKey("air_quality_readings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reading_id = db.Column(db.String(64), nullable=False)       # copy of raw reading_id
    sensor_id = db.Column(
        db.String(50), db.ForeignKey("sensors.sensor_id"), nullable=False
    )
    timestamp = db.Column(db.DateTime, nullable=False)          # naive UTC, as in raw

    # raw values copied for side-by-side display (nullable: raw can be bad)
    raw_pm25 = db.Column(db.Float)
    raw_pm10 = db.Column(db.Float)
    raw_co = db.Column(db.Float)
    raw_no2 = db.Column(db.Float)
    raw_temperature = db.Column(db.Float)
    raw_humidity = db.Column(db.Float)

    # Kalman estimates (NULL when no estimate is available)
    filtered_pm25 = db.Column(db.Float)
    filtered_pm10 = db.Column(db.Float)
    filtered_co = db.Column(db.Float)
    filtered_no2 = db.Column(db.Float)
    filtered_temperature = db.Column(db.Float)
    filtered_humidity = db.Column(db.Float)

    quality_status = db.Column(db.String(20), nullable=False)
    quality_flags = db.Column(db.JSON)       # {"pm25": ["outlier"], ...}
    processing_timestamp = db.Column(db.DateTime, nullable=False, default=utc_now)

    raw_reading = db.relationship("AirQualityReading", lazy="joined", viewonly=True)

    __table_args__ = (
        db.UniqueConstraint("raw_reading_id", name="uq_processed_readings_raw_reading_id"),
        db.UniqueConstraint("reading_id", name="uq_processed_readings_reading_id"),
        db.UniqueConstraint("sensor_id", "timestamp", name="uq_processed_readings_sensor_timestamp"),
        db.CheckConstraint(
            "quality_status IN ('good', 'suspect', 'degraded', 'poor')",
            name="quality_status_valid",
        ),
        db.Index("ix_processed_readings_timestamp", "timestamp"),
    )

    def to_dict(self):
        params = ("pm25", "pm10", "co", "no2", "temperature", "humidity")
        return {
            "id": self.id,
            "reading_id": self.reading_id,
            "sensor_id": self.sensor_id,
            "timestamp": self.timestamp.isoformat() + "Z",
            "raw": {p: getattr(self, f"raw_{p}") for p in params},
            "filtered": {p: getattr(self, f"filtered_{p}") for p in params},
            "quality_status": self.quality_status,
            "quality_flags": self.quality_flags or {},
            "processing_timestamp": self.processing_timestamp.isoformat() + "Z",
        }