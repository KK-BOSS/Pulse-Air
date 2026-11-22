"""Shared pytest fixtures for the Pulse Air backend tests.

Every test gets its own temporary SQLite file, so tests never touch pulse_air.db
and never affect each other.
"""
import itertools
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from config import Config
from database.db import db

SENSOR_IDS = ["SIM-T1", "SIM-T2", "SIM-T3"]

# Every test timestamp is measured from one hour ago, so none of them is "in the future".
BASE_TIME = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0)


@pytest.fixture
def app_factory(tmp_path):
    """Build apps on temporary database files.

    Calling it twice with the same file name simulates a server restart
    on the same database.
    """
    created = []

    def build(db_file="test.db"):
        uri = f"sqlite:///{(tmp_path / db_file).as_posix()}"
        config = type("TestConfig", (Config,), {"SQLALCHEMY_DATABASE_URI": uri, "TESTING": True})
        app = create_app(config)
        with app.app_context():
            db.create_all()
        created.append(app)
        return app

    yield build

    for app in created:   # release the database files (needed on Windows)
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


@pytest.fixture
def app(app_factory):
    return app_factory()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def code_of():
    """The error code of an API error response (or None)."""
    def _code(response):
        return ((response.get_json() or {}).get("error") or {}).get("code")
    return _code


@pytest.fixture
def ts():
    """ts(n) is the API timestamp string n seconds after the test base time."""
    def _ts(seconds):
        return (BASE_TIME + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _ts


@pytest.fixture
def make_reading(ts):
    """Build a valid reading payload with a unique id and a new timestamp each call.

    Any field can be replaced:  make_reading("SIM-T2", pm25=-1.0)
    """
    counter = itertools.count(1)

    def _make(sensor_id="SIM-T1", **changes):
        reading = {
            "reading_id": f"test-{uuid.uuid4().hex}",
            "sensor_id": sensor_id,
            "timestamp": ts(next(counter)),
            "pm25": 20.0, "pm10": 35.0, "co": 0.6, "no2": 22.0,
            "temperature": 28.0, "humidity": 55.0,
        }
        reading.update(changes)
        return reading

    return _make


@pytest.fixture
def sensors(client):
    """Register three sensors and return their IDs."""
    for sensor_id in SENSOR_IDS:
        response = client.post(
            "/api/sensors", json={"sensor_id": sensor_id, "location": f"Test site {sensor_id}"}
        )
        assert response.status_code == 201
    return list(SENSOR_IDS)


@pytest.fixture
def loaded(client, sensors, make_reading, ts):
    """Store 5 readings for each of the 3 sensors (15 in total).

    Returns {sensor_id: [payloads, oldest first]}. All sensors share the same five
    timestamps, which is allowed because uniqueness is per sensor.
    """
    sent = {}
    for index, sensor_id in enumerate(sensors):
        sent[sensor_id] = []
        for k in range(5):
            payload = make_reading(sensor_id, timestamp=ts(100 + 10 * k), pm25=10.0 + k + 100 * index)
            response = client.post("/api/sensor/data", json=payload)
            assert response.status_code == 201, response.get_json()
            sent[sensor_id].append(payload)
    return sent