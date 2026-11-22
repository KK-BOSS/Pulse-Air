"""Raw air quality reading model.

Rows in this table are RAW sensor measurements. They are append-only: no code
updates or deletes them. Filtered values, anomaly scores, AQI results and
predictions get their own tables in later tasks.
"""
from database.db import db, to_iso, utc_now


class AirQualityReading(db.Model):
    __tablename__ = "air_quality_readings"

    id = db.Column(db.Integer, primary_key=True)
    # Unique identity of this reading, used for duplicate detection.
    reading_id = db.Column(db.String(64), unique=True, nullable=False)
    sensor_id = db.Column(
        db.String(50), db.ForeignKey("sensors.sensor_id"), nullable=False
    )

    pm25 = db.Column(db.Float, nullable=False)         # ug/m3
    pm10 = db.Column(db.Float, nullable=False)         # ug/m3
    co = db.Column(db.Float, nullable=False)           # mg/m3
    no2 = db.Column(db.Float, nullable=False)          # ug/m3
    temperature = db.Column(db.Float, nullable=False)  # deg C
    humidity = db.Column(db.Float, nullable=False)     # %

    # When the sensor took the measurement (UTC, as reported by the sensor).
    timestamp = db.Column(db.DateTime, nullable=False, index=True)
    # When the server received it (UTC).
    received_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    sensor = db.relationship("Sensor", back_populates="readings")

    __table_args__ = (
        # One reading per sensor per timestamp. This also gives us the
        # (sensor_id, timestamp) index used by history queries.
        db.UniqueConstraint(
            "sensor_id", "timestamp", name="uq_air_quality_readings_sensor_timestamp"
        ),
        db.CheckConstraint("pm25 >= 0", name="pm25_non_negative"),
        db.CheckConstraint("pm10 >= 0", name="pm10_non_negative"),
        db.CheckConstraint("co >= 0", name="co_non_negative"),
        db.CheckConstraint("no2 >= 0", name="no2_non_negative"),
        db.CheckConstraint("humidity >= 0 AND humidity <= 100", name="humidity_percent"),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "reading_id": self.reading_id,
            "sensor_id": self.sensor_id,
            "pm25": self.pm25,
            "pm10": self.pm10,
            "co": self.co,
            "no2": self.no2,
            "temperature": self.temperature,
            "humidity": self.humidity,
            "timestamp": to_iso(self.timestamp),
            "received_at": to_iso(self.received_at),
        }