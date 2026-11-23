"""FilterState: where each (sensor, parameter) filter stopped.

Saved in the same transaction as the processed rows, so a restart continues
exactly where the last run ended. It holds only preprocessing memory, never
measurements that matter more than the raw table.
"""
from database.db import db, utc_now


class FilterState(db.Model):
    __tablename__ = "filter_states"

    id = db.Column(db.Integer, primary_key=True)
    sensor_id = db.Column(
        db.String(50), db.ForeignKey("sensors.sensor_id"), nullable=False
    )
    parameter = db.Column(db.String(20), nullable=False)

    # Kalman state
    kalman_x = db.Column(db.Float)
    kalman_p = db.Column(db.Float)
    n_updates = db.Column(db.Integer, nullable=False, default=0)
    last_timestamp = db.Column(db.DateTime)
    last_update_timestamp = db.Column(db.DateTime)

    # outlier window + missing-value run
    outlier_state = db.Column(db.JSON)
    missing_run = db.Column(db.Integer, nullable=False, default=0)

    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        db.UniqueConstraint("sensor_id", "parameter", name="uq_filter_states_sensor_parameter"),
        db.CheckConstraint("n_updates >= 0", name="n_updates_non_negative"),
        db.CheckConstraint("missing_run >= 0", name="missing_run_non_negative"),
    )
    