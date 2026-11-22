"""Database instance and initialisation."""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now() -> datetime:
    """Current time in UTC (used as the default for timestamp columns)."""
    return datetime.now(timezone.utc)


def to_iso(dt: datetime | None) -> str | None:
    """Convert a datetime to an ISO-8601 UTC string like 2026-11-22T07:30:00Z."""
    if dt is None:
        return None
    return dt.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def init_db(app) -> None:
    """Bind the database to the Flask app and create tables if they don't exist."""
    db.init_app(app)
    with app.app_context():
        import models  # noqa: F401  (importing registers the tables)

        db.create_all()
        