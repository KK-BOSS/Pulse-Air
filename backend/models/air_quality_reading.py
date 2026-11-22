"""Air quality reading model."""
from database.db import db, to_iso, utc_now


class AirQualityReading(db.Model):
    __tablename__ = "air_quality_readings"

    id = db.Column(db.Integer, primary_key=True)
    sensor_id = db.Column(
        db.String(50), db.ForeignKey("sensors.sensor_id"), nullable=False, index=True
    )
    pm25 = db.Column(db.Float, nullable=False)
    pm10 = db.Column(db.Float, nullable=False)
    co = db.Column(db.Float, nullable=False)
    no2 = db.Column(db.Float, nullable=False)
    temperature = db.Column(db.Float, nullable=False)
    humidity = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sensor_id": self.sensor_id,
            "pm25": self.pm25,
            "pm10": self.pm10,
            "co": self.co,
            "no2": self.no2,
            "temperature": self.temperature,
            "humidity": self.humidity,
            "timestamp": to_iso(self.timestamp),
        }