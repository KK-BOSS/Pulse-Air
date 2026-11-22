"""Log of rejected ingestion attempts (kept so statistics survive restarts)."""
from database.db import db, to_iso, utc_now


class IngestionRejection(db.Model):
    __tablename__ = "ingestion_rejections"

    id = db.Column(db.Integer, primary_key=True)
    received_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    # Exactly what the client claimed. May not match any registered sensor,
    # so there is deliberately no foreign key here.
    sensor_id = db.Column(db.String(64), nullable=True)
    reading_id = db.Column(db.String(64), nullable=True)
    error_code = db.Column(db.String(40), nullable=False)
    message = db.Column(db.String(255), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "received_at": to_iso(self.received_at),
            "sensor_id": self.sensor_id,
            "reading_id": self.reading_id,
            "error_code": self.error_code,
            "message": self.message,
        }