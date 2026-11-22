"""Database instance, migrations and initialisation."""
import sqlite3
from datetime import datetime, timezone

from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData, event
from sqlalchemy.engine import Engine

# Predictable names for constraints and indexes. Alembic needs named constraints
# to change SQLite tables safely in later migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
migrate = Migrate()


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores foreign keys unless this is switched on for every connection."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def utc_now() -> datetime:
    """Current time in UTC (used as the default for timestamp columns)."""
    return datetime.now(timezone.utc)


def to_iso(dt: datetime | None) -> str | None:
    """Convert a datetime to an ISO-8601 UTC string like 2026-11-22T07:30:00Z."""
    if dt is None:
        return None
    return dt.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def init_db(app) -> None:
    """Bind the database and the migration tool to the Flask app.

    Tables are NOT created here. They are created by migrations:
        flask db upgrade
    """
    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    import models  # noqa: F401  (importing registers the tables so Alembic can see them)