"""Tests for sensor registration, the sensor list and /api/ingestion/stats."""
from datetime import datetime, timedelta, timezone

import pytest

from services import sensor_service

INGEST = "/api/sensor/data"
STATS = "/api/ingestion/stats"


# ---------------------------------------------------------------- statistics
def test_stats_on_an_empty_database(client):
    data = client.get(STATS).get_json()["data"]
    assert data["total_received"] == 0
    assert data["stored"] == 0
    assert data["rejected"] == 0
    assert data["registered_sensors"] == 0
    assert data["rejected_by_reason"] == {}
    assert data["latest_ingestion_at"] is None


def test_stats_count_stored_and_rejected_readings(client, sensors, make_reading):
    good = make_reading()
    assert client.post(INGEST, json=good).status_code == 201
    assert client.post(INGEST, json=make_reading("SIM-T2")).status_code == 201
    client.post(INGEST, json=good)                          # duplicate
    client.post(INGEST, json=make_reading(pm25=-1.0))       # out of range
    client.post(INGEST, json=make_reading("NOPE"))          # unknown sensor

    data = client.get(STATS).get_json()["data"]
    assert data["stored"] == 2
    assert data["rejected"] == 3
    assert data["total_received"] == 5
    assert data["registered_sensors"] == 3
    assert data["rejected_by_reason"] == {
        "DUPLICATE_READING": 1, "OUT_OF_RANGE": 1, "SENSOR_NOT_FOUND": 1}
    assert data["latest_ingestion_at"] is not None
    assert data["latest_rejection_at"] is not None


# ---------------------------------------------------------------- sensor list
def test_sensor_list_is_empty_on_a_new_database(client):
    response = client.get("/api/sensors")
    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_sensor_list_shows_counts_and_connectivity(client, sensors, make_reading):
    sent = [make_reading("SIM-T1") for _ in range(3)]
    for payload in sent:
        assert client.post(INGEST, json=payload).status_code == 201

    rows = {s["sensor_id"]: s for s in client.get("/api/sensors").get_json()["data"]}
    assert rows["SIM-T1"]["readings_count"] == 3
    assert rows["SIM-T1"]["connectivity"] == "online"
    assert rows["SIM-T1"]["last_reading_at"] == sent[-1]["timestamp"]
    assert rows["SIM-T2"]["connectivity"] == "no-data"
    assert rows["SIM-T2"]["readings_count"] == 0
    assert rows["SIM-T2"]["last_reading_at"] is None


@pytest.mark.parametrize("age_seconds, expected", [
    (None, "no-data"), (10, "online"), (120, "delayed"), (600, "offline"),
])
def test_connectivity_thresholds(app, age_seconds, expected):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    last = None if age_seconds is None else now - timedelta(seconds=age_seconds)
    with app.app_context():
        assert sensor_service.connectivity_status(last) == expected


# ---------------------------------------------------------------- registration
def test_register_a_sensor(client):
    response = client.post("/api/sensors", json={"sensor_id": "SIM-NEW", "location": "Roof"})
    assert response.status_code == 201
    assert response.get_json()["data"]["sensor_id"] == "SIM-NEW"
    assert response.get_json()["data"]["status"] == "active"


def test_registering_the_same_sensor_twice_gives_409(client, code_of):
    body = {"sensor_id": "SIM-NEW", "location": "Roof"}
    assert client.post("/api/sensors", json=body).status_code == 201
    again = client.post("/api/sensors", json=body)
    assert again.status_code == 409
    assert code_of(again) == "SENSOR_EXISTS"


@pytest.mark.parametrize("payload", [
    {"location": "no id"},
    {"sensor_id": "bad id!", "location": "x"},
    {"sensor_id": "SIM-X"},
    {"sensor_id": "SIM-X", "location": "x", "status": "exploded"},
], ids=["no-sensor_id", "bad-sensor_id", "no-location", "bad-status"])
def test_invalid_sensor_registration_is_rejected(client, code_of, payload):
    response = client.post("/api/sensors", json=payload)
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    