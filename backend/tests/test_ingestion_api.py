"""Tests for POST /api/sensor/data: validation, rejection and storage."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from models import AirQualityReading, IngestionRejection

URL = "/api/sensor/data"

REQUIRED_FIELDS = [
    "reading_id", "sensor_id", "timestamp",
    "pm25", "pm10", "co", "no2", "temperature", "humidity",
]
POLLUTANTS = ["pm25", "pm10", "co", "no2"]
FUTURE_TIMESTAMP = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")


def stored_count(app):
    with app.app_context():
        return AirQualityReading.query.count()


# ---------------------------------------------------------------- 1. valid reading
def test_valid_reading_is_stored(client, app, sensors, make_reading):
    payload = make_reading(
        "SIM-T1", pm25=35.2, pm10=60.1, co=0.8, no2=28.4, temperature=27.5, humidity=55.0
    )
    response = client.post(URL, json=payload)
    body = response.get_json()

    assert response.status_code == 201
    assert body["success"] is True
    for field, value in payload.items():
        assert body["data"][field] == value
    assert body["data"]["received_at"] is not None

    with app.app_context():   # the raw values are stored exactly as they were sent
        row = AirQualityReading.query.filter_by(reading_id=payload["reading_id"]).one()
        assert (row.pm25, row.pm10, row.co, row.no2, row.temperature, row.humidity) == (
            35.2, 60.1, 0.8, 28.4, 27.5, 55.0)


# ---------------------------------------------------------------- 2. missing parameters
@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(client, app, sensors, make_reading, code_of, field):
    payload = make_reading()
    del payload[field]
    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert field in response.get_json()["error"]["details"]
    assert stored_count(app) == 0


def test_empty_object_reports_every_field(client, sensors, code_of):
    response = client.post(URL, json={})
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert set(response.get_json()["error"]["details"]) == set(REQUIRED_FIELDS)


# ---------------------------------------------------------------- 3. negative values
@pytest.mark.parametrize("field", POLLUTANTS)
def test_negative_pollutant_is_rejected(client, app, sensors, make_reading, code_of, field):
    response = client.post(URL, json=make_reading(**{field: -1.0}))

    assert response.status_code == 400
    assert code_of(response) == "OUT_OF_RANGE"
    assert field in response.get_json()["error"]["details"]
    assert stored_count(app) == 0


@pytest.mark.parametrize("field, value", [("humidity", 101.0), ("humidity", -1.0), ("temperature", 200.0)])
def test_values_outside_physical_limits_are_rejected(client, app, sensors, make_reading, code_of, field, value):
    response = client.post(URL, json=make_reading(**{field: value}))
    assert response.status_code == 400
    assert code_of(response) == "OUT_OF_RANGE"
    assert stored_count(app) == 0


# ---------------------------------------------------------------- 4. invalid sensor ID
def test_unregistered_sensor_is_rejected(client, app, sensors, make_reading, code_of):
    response = client.post(URL, json=make_reading("NOPE"))
    assert response.status_code == 404
    assert code_of(response) == "SENSOR_NOT_FOUND"
    assert stored_count(app) == 0


def test_malformed_sensor_id_is_rejected(client, sensors, make_reading, code_of):
    response = client.post(URL, json=make_reading("bad id!"))
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert "sensor_id" in response.get_json()["error"]["details"]


# ---------------------------------------------------------------- 5. duplicates
def test_duplicate_reading_id_is_rejected(client, app, sensors, make_reading, code_of):
    original = make_reading()
    assert client.post(URL, json=original).status_code == 201

    resend = client.post(URL, json=original)                 # exact resend
    assert resend.status_code == 409
    assert code_of(resend) == "DUPLICATE_READING"

    reused_id = make_reading(reading_id=original["reading_id"], pm25=99.0)   # same id, new data
    clash = client.post(URL, json=reused_id)
    assert clash.status_code == 409
    assert code_of(clash) == "DUPLICATE_READING"

    assert stored_count(app) == 1
    with app.app_context():   # the first reading was not overwritten
        assert AirQualityReading.query.one().pm25 == 20.0


def test_same_sensor_and_timestamp_is_rejected(client, app, sensors, make_reading, code_of):
    first = make_reading()
    assert client.post(URL, json=first).status_code == 201

    clash = client.post(URL, json=make_reading(timestamp=first["timestamp"]))   # new reading_id
    assert clash.status_code == 409
    assert code_of(clash) == "DUPLICATE_TIMESTAMP"
    assert stored_count(app) == 1


def test_same_timestamp_on_different_sensors_is_allowed(client, sensors, make_reading):
    a = make_reading("SIM-T1")
    b = make_reading("SIM-T2", timestamp=a["timestamp"])
    assert client.post(URL, json=a).status_code == 201
    assert client.post(URL, json=b).status_code == 201


# ---------------------------------------------------------------- 6. invalid timestamp
@pytest.mark.parametrize(
    "bad_timestamp",
    ["yesterday", "2026-13-45T00:00:00Z", "2026-11-22T08:00:00", 1700000000, FUTURE_TIMESTAMP],
    ids=["text", "impossible-date", "no-timezone", "number", "future"],
)
def test_invalid_timestamp_is_rejected(client, app, sensors, make_reading, code_of, bad_timestamp):
    response = client.post(URL, json=make_reading(timestamp=bad_timestamp))
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert "timestamp" in response.get_json()["error"]["details"]
    assert stored_count(app) == 0


# ---------------------------------------------------------------- other bad input
@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_nan_and_infinity_are_rejected(client, app, sensors, make_reading, code_of, literal):
    # Python's JSON parser accepts these literals, so the API must reject them itself.
    body = json.dumps(make_reading()).replace('"pm25": 20.0', f'"pm25": {literal}')
    assert literal in body

    response = client.post(URL, data=body, content_type="application/json")
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert "pm25" in response.get_json()["error"]["details"]
    assert stored_count(app) == 0


def test_number_sent_as_text_is_rejected(client, app, sensors, make_reading, code_of):
    response = client.post(URL, json=make_reading(pm10="25"))
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"
    assert stored_count(app) == 0


@pytest.mark.parametrize("raw_body", ["this is not json", "[1, 2, 3]", "42", ""])
def test_body_that_is_not_a_json_object_is_rejected(client, code_of, raw_body):
    response = client.post(URL, data=raw_body, content_type="application/json")
    assert response.status_code == 400
    assert code_of(response) == "INVALID_JSON"


# ---------------------------------------------------------------- 7. multiple sensors
def test_multiple_sensors_can_submit(client, app, sensors, make_reading):
    for sensor_id in sensors:
        for _ in range(4):
            assert client.post(URL, json=make_reading(sensor_id)).status_code == 201

    with app.app_context():
        for sensor_id in sensors:
            assert AirQualityReading.query.filter_by(sensor_id=sensor_id).count() == 4

    current = client.get("/api/air-quality/current").get_json()["data"]
    assert sorted(r["sensor_id"] for r in current) == sorted(sensors)


# ---------------------------------------------------------------- bookkeeping and raw data
def test_every_rejection_is_logged(client, app, sensors, make_reading):
    client.post(URL, json=make_reading(pm25=-1.0))
    client.post(URL, json=make_reading("NOPE"))
    with app.app_context():
        codes = sorted(row.error_code for row in IngestionRejection.query.all())
    assert codes == ["OUT_OF_RANGE", "SENSOR_NOT_FOUND"]


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_raw_readings_cannot_be_modified_through_the_api(client, app, sensors, make_reading, method):
    assert client.post(URL, json=make_reading()).status_code == 201
    for url in (URL, "/api/air-quality/history", "/api/air-quality/current"):
        assert getattr(client, method)(url).status_code == 405
    assert stored_count(app) == 1
    