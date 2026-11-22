"""Persistence across a server restart, and the real migration files."""
from datetime import datetime
from pathlib import Path

import pytest
from flask_migrate import upgrade
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app import create_app
from config import Config
from database.db import db
from models import AirQualityReading, Sensor

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
INGEST = "/api/sensor/data"


def shut_down(app):
    """Release the database file, like stopping the server."""
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


# ---------------------------------------------------------------- 10. restart
def test_data_survives_a_server_restart(app_factory, make_reading, code_of):
    first_run = app_factory("restart.db")
    client = first_run.test_client()
    client.post("/api/sensors", json={"sensor_id": "SIM-T1", "location": "Persistence test"})
    readings = [make_reading("SIM-T1") for _ in range(3)]
    for payload in readings:
        assert client.post(INGEST, json=payload).status_code == 201
    assert client.post(INGEST, json=make_reading("NOPE")).status_code == 404   # one rejection
    shut_down(first_run)                                                       # server stops

    second_run = app_factory("restart.db")                                     # server starts again
    client = second_run.test_client()

    history = client.get("/api/air-quality/history", query_string={"order": "asc"}).get_json()
    assert [r["reading_id"] for r in history["data"]] == [r["reading_id"] for r in readings]

    stats = client.get("/api/ingestion/stats").get_json()["data"]
    assert stats["stored"] == 3
    assert stats["rejected"] == 1

    again = client.post(INGEST, json=readings[0])          # duplicate detection still works
    assert again.status_code == 409
    assert code_of(again) == "DUPLICATE_READING"
    assert client.post(INGEST, json=make_reading("SIM-T1")).status_code == 201   # new data accepted


# ---------------------------------------------------------------- migrations
@pytest.fixture
def migrated_app(tmp_path):
    """An app whose database was built by the REAL migration files, not create_all()."""
    uri = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    config = type("MigratedConfig", (Config,), {"SQLALCHEMY_DATABASE_URI": uri, "TESTING": True})
    app = create_app(config)
    with app.app_context():
        upgrade(directory=str(MIGRATIONS_DIR))
    yield app
    shut_down(app)


def test_migrations_create_the_expected_tables(migrated_app):
    with migrated_app.app_context():
        tables = set(inspect(db.engine).get_table_names())
    assert {"sensors", "air_quality_readings", "ingestion_rejections", "alembic_version"} <= tables


VALID_READING = dict(
    reading_id="m-1", sensor_id="SIM-M1", timestamp=datetime(2026, 1, 1, 12, 0, 0),
    pm25=10.0, pm10=20.0, co=0.5, no2=15.0, temperature=25.0, humidity=50.0,
)


@pytest.mark.parametrize("changes", [
    {"timestamp": datetime(2026, 1, 1, 12, 0, 1)},                                   # same reading_id
    {"reading_id": "m-2"},                                                           # same sensor + timestamp
    {"reading_id": "m-3", "timestamp": datetime(2026, 1, 1, 12, 0, 2), "pm25": -1.0},
    {"reading_id": "m-4", "timestamp": datetime(2026, 1, 1, 12, 0, 3), "humidity": 101.0},
    {"reading_id": "m-5", "timestamp": datetime(2026, 1, 1, 12, 0, 4), "sensor_id": "NOPE"},
], ids=["duplicate-reading_id", "duplicate-sensor-timestamp", "negative-pm25",
        "humidity-over-100", "unknown-sensor"])
def test_migrated_schema_enforces_the_rules(migrated_app, changes):
    with migrated_app.app_context():
        db.session.add(Sensor(sensor_id="SIM-M1", location="Migration test"))
        db.session.add(AirQualityReading(**VALID_READING))
        db.session.commit()

        db.session.add(AirQualityReading(**{**VALID_READING, **changes}))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()