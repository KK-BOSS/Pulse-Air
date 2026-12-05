"""Sensor model."""
from database.db import db, to_iso, utc_now

SOURCE_SIMULATED = "simulated"
SOURCE_CPCB_HISTORICAL = "cpcb_historical"
SENSOR_SOURCES = (SOURCE_SIMULATED, SOURCE_CPCB_HISTORICAL)


class Sensor(db.Model):
    __tablename__ = "sensors"

    id = db.Column(db.Integer, primary_key=True)
    sensor_id = db.Column(db.String(50), unique=True, nullable=False)
    location = db.Column(db.String(120), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active")
    # Where this sensor's data comes from: a simulated sensor, or an archive of
    # real CPCB station measurements imported from files (never mixed up).
    source = db.Column(
        db.String(20), nullable=False, default=SOURCE_SIMULATED,
        server_default=SOURCE_SIMULATED,
    )
    # Optional per-sensor overrides of the default validation limits,
    # for example {"pm25": [0, 500]}. NULL means "use the defaults".
    measurement_limits = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    # Query-style relationship: sensor.readings.count() never loads every row.
    readings = db.relationship(
        "AirQualityReading", back_populates="sensor", lazy="dynamic"
    )

    __table_args__ = (
        db.CheckConstraint(
            "source IN ('simulated', 'cpcb_historical')", name="source_valid"
        ),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sensor_id": self.sensor_id,
            "location": self.location,
            "status": self.status,
            "source": self.source,
            "measurement_limits": self.measurement_limits,
            "created_at": to_iso(self.created_at),
        }
