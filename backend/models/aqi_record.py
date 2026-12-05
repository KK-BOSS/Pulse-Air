"""AQIRecord: the CPCB AQI calculated from one processed reading.

One row per processed reading (unique foreign key), so the same reading can't
be calculated twice. It only ever READS processed data; raw and processed rows
are never changed. Sub-indices are stored per pollutant, and NULL means "not
available" -- never zero. When there isn't enough data the status is
``insufficient_data`` and the overall AQI, category and dominant pollutant are
all NULL, so an incomplete calculation can't be mistaken for a valid one.
"""
from database.db import db, utc_now

CALCULATION_STATUSES = ("valid", "insufficient_data")
SUB_INDEX_POLLUTANTS = ("pm25", "pm10", "co", "no2", "so2", "o3", "nh3", "pb")

_SUB_INDEX_RANGE = " AND ".join(
    f"({p}_sub_index IS NULL OR {p}_sub_index BETWEEN 0 AND 500)" for p in SUB_INDEX_POLLUTANTS)


class AQIRecord(db.Model):
    __tablename__ = "aqi_records"

    id = db.Column(db.Integer, primary_key=True)

    # source: exactly one processed reading per AQI record (one-to-one)
    processed_reading_id = db.Column(
        db.Integer,
        db.ForeignKey("processed_readings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sensor_id = db.Column(
        db.String(50), db.ForeignKey("sensors.sensor_id"), nullable=False
    )
    timestamp = db.Column(db.DateTime, nullable=False)          # naive UTC, as in raw

    # one sub-index per pollutant; NULL = not available (never zero)
    pm25_sub_index = db.Column(db.Integer)
    pm10_sub_index = db.Column(db.Integer)
    co_sub_index = db.Column(db.Integer)
    no2_sub_index = db.Column(db.Integer)
    so2_sub_index = db.Column(db.Integer)     # not measured yet; reserved
    o3_sub_index = db.Column(db.Integer)      # not measured yet; reserved
    nh3_sub_index = db.Column(db.Integer)     # not measured yet; reserved
    pb_sub_index = db.Column(db.Integer)      # not measured yet; reserved

    overall_aqi = db.Column(db.Integer)                         # NULL when insufficient
    aqi_category = db.Column(db.String(20))
    dominant_pollutant = db.Column(db.String(20))
    calculation_status = db.Column(db.String(20), nullable=False)
    pollutants_available = db.Column(db.JSON)    # ["pm25", "pm10", ...] used in the result
    details = db.Column(db.JSON)                 # averages, hours covered, exclusions, notes
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    processed_reading = db.relationship("ProcessedReading", lazy="select", viewonly=True)

    __table_args__ = (
        db.UniqueConstraint("processed_reading_id", name="uq_aqi_records_processed_reading_id"),
        db.CheckConstraint(
            "calculation_status IN ('valid', 'insufficient_data')",
            name="calculation_status_valid",
        ),
        db.CheckConstraint(
            "overall_aqi IS NULL OR overall_aqi BETWEEN 0 AND 500",
            name="overall_aqi_range",
        ),
        db.CheckConstraint(_SUB_INDEX_RANGE, name="sub_indices_range"),
        db.CheckConstraint(
            "(calculation_status = 'valid' AND overall_aqi IS NOT NULL "
            "AND aqi_category IS NOT NULL AND dominant_pollutant IS NOT NULL) OR "
            "(calculation_status = 'insufficient_data' AND overall_aqi IS NULL "
            "AND aqi_category IS NULL AND dominant_pollutant IS NULL)",
            name="status_matches_result",
        ),
        db.Index("ix_aqi_records_sensor_timestamp", "sensor_id", "timestamp"),
        db.Index("ix_aqi_records_timestamp", "timestamp"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "processed_reading_id": self.processed_reading_id,
            "sensor_id": self.sensor_id,
            "timestamp": self.timestamp.isoformat() + "Z",
            "sub_indices": {p: getattr(self, f"{p}_sub_index") for p in SUB_INDEX_POLLUTANTS},
            "overall_aqi": self.overall_aqi,
            "aqi_category": self.aqi_category,
            "dominant_pollutant": self.dominant_pollutant,
            "calculation_status": self.calculation_status,
            "pollutants_available": self.pollutants_available or [],
            "details": self.details or {},
            "created_at": self.created_at.isoformat() + "Z",
        }