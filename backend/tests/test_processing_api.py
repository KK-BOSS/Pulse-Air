"""Tests for the /api/processing/* endpoints.

Raw data is inserted directly into the database (as the ingestion pipeline
would store it), so these tests focus on preprocessing and its API.
"""
import random
from datetime import datetime, timedelta, timezone

import pytest

from database.db import db, utc_now
from models import AirQualityReading, ProcessedReading, Sensor

BASE = {"pm25": 60.0, "pm10": 110.0, "co": 1.2, "no2": 40.0, "temperature": 28.0, "humidity": 55.0}
NOISE = {"pm25": 3.0, "pm10": 5.0, "co": 0.05, "no2": 2.0, "temperature": 0.2, "humidity": 1.0}
START = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None, microsecond=0)
RAW_COLS = ("id", "reading_id", "sensor_id", "pm25", "pm10", "co", "no2",
            "temperature", "humidity", "timestamp")


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def seed(app):
    """seed(sensor_id, n) stores n raw readings, 10 s apart."""
    def _seed(sensor_id, n, offset=0.0, seed_value=1, first=0):
        rng = random.Random(seed_value)
        with app.app_context():
            if not Sensor.query.filter_by(sensor_id=sensor_id).first():
                db.session.add(Sensor(sensor_id=sensor_id, location=sensor_id, status="active"))
            for i in range(first, first + n):
                                # the offset only moves the particulate readings, so that humidity
                # and the other columns stay inside the database CHECK limits
                shift = {"pm25": offset, "pm10": offset}
                vals = {p: BASE[p] + shift.get(p, 0.0) + rng.gauss(0, NOISE[p]) for p in BASE}
                db.session.add(AirQualityReading(
                    reading_id=f"{sensor_id}-{i}", sensor_id=sensor_id,
                    timestamp=START + timedelta(seconds=10 * i), received_at=utc_now(), **vals))
            db.session.commit()
    return _seed


def raw_snapshot(app):
    with app.app_context():
        return [tuple(getattr(r, c) for c in RAW_COLS)
                for r in AirQualityReading.query.order_by(AirQualityReading.id)]


def run(client, **body):
    return client.post("/api/processing/run", json=body)


# ------------------------------------------------------------------ run ----
def test_run_with_no_data_is_ok_and_says_nothing_to_process(client):
    response = run(client)
    body = response.get_json()
    assert response.status_code == 200 and body["success"] is True
    assert body["message"] == "Nothing to process."
    assert body["data"]["total_processed"] == 0


def test_run_processes_all_readings_and_leaves_raw_untouched(client, app, seed):
    seed("S1", 40)
    seed("S2", 30, offset=100, seed_value=2)
    before = raw_snapshot(app)
    response = run(client)
    data = response.get_json()["data"]
    assert response.status_code == 200
    assert data["total_processed"] == 70 and data["remaining_unprocessed"] == 0
    assert set(data["sensors"]) == {"S1", "S2"}
    assert raw_snapshot(app) == before


def test_running_twice_processes_nothing_the_second_time(client, seed):
    seed("S1", 30)
    run(client)
    again = run(client).get_json()
    assert again["data"]["total_processed"] == 0
    assert again["message"] == "Nothing to process."


def test_run_for_one_sensor_only(client, seed):
    seed("S1", 20)
    seed("S2", 20, seed_value=2)
    data = run(client, sensor_id="S2").get_json()["data"]
    assert list(data["sensors"]) == ["S2"] and data["remaining_unprocessed"] == 0
    stats = client.get("/api/processing/stats").get_json()["data"]
    assert stats["unprocessed"] == 20


def test_run_with_small_batches_still_finishes(client, seed):
    seed("S1", 50)
    data = run(client, batch_size=10).get_json()["data"]
    assert data["total_processed"] == 50 and data["batches"] == 5


@pytest.mark.parametrize("bad", [0, -5, "ten", 2.5, True, 999999])
def test_run_rejects_bad_batch_size(client, code_of, bad):
    response = run(client, batch_size=bad)
    assert response.status_code == 400 and code_of(response) == "VALIDATION_ERROR"


def test_run_rejects_unknown_sensor(client, code_of):
    response = run(client, sensor_id="NOPE")
    assert response.status_code == 404 and code_of(response) == "SENSOR_NOT_FOUND"


def test_run_rejects_non_object_body(client, code_of):
    response = client.post("/api/processing/run", json=[1, 2, 3])
    assert response.status_code == 400 and code_of(response) == "VALIDATION_ERROR"


# ------------------------------------------------------------- readings ----
def test_readings_show_raw_and_filtered_side_by_side(client, seed):
    seed("S1", 40)
    run(client)
    body = client.get("/api/processing/readings?sensor_id=S1&per_page=5").get_json()
    assert body["meta"]["total"] == 40 and body["meta"]["pages"] == 8
    item = body["data"][0]
    assert set(item) >= {"reading_id", "sensor_id", "timestamp", "raw", "filtered",
                         "quality_status", "quality_flags"}
    assert set(item["raw"]) == set(BASE) == set(item["filtered"])
    assert item["raw"]["pm25"] != item["filtered"]["pm25"]
    assert item["timestamp"].endswith("Z")


def test_readings_order_and_pagination(client, seed):
    seed("S1", 25)
    run(client)
    newest = client.get("/api/processing/readings?per_page=100").get_json()["data"]
    oldest = client.get("/api/processing/readings?per_page=100&order=asc").get_json()["data"]
    assert [r["timestamp"] for r in newest] == sorted([r["timestamp"] for r in newest], reverse=True)
    assert [r["reading_id"] for r in oldest] == [r["reading_id"] for r in reversed(newest)]
    page3 = client.get("/api/processing/readings?per_page=10&page=3").get_json()
    assert len(page3["data"]) == 5
    beyond = client.get("/api/processing/readings?per_page=10&page=9").get_json()
    assert beyond["data"] == [] and beyond["success"] is True


def test_readings_time_window_and_sensor_filter(client, seed):
    seed("S1", 30)
    seed("S2", 30, seed_value=2)
    run(client)
    start, end = iso(START + timedelta(seconds=100)), iso(START + timedelta(seconds=190))
    body = client.get(f"/api/processing/readings?sensor_id=S1&start_time={start}&end_time={end}"
                      "&per_page=100").get_json()
    assert body["meta"]["total"] == 10
    assert {r["sensor_id"] for r in body["data"]} == {"S1"}


def test_readings_quality_status_filter(client, app, seed):
    seed("S1", 40)
    with app.app_context():
        spike = AirQualityReading.query.filter_by(reading_id="S1-30").one()
        spike.pm25 = 900.0
        db.session.commit()
    run(client)
    body = client.get("/api/processing/readings?quality_status=suspect").get_json()
    assert body["meta"]["total"] >= 1
    spiked = [r for r in body["data"] if r["reading_id"] == "S1-30"][0]
    assert spiked["raw"]["pm25"] == 900.0 and spiked["filtered"]["pm25"] < 200
    assert "outlier" in spiked["quality_flags"]["pm25"]
    assert client.get("/api/processing/readings?quality_status=good").get_json()["meta"]["total"] > 0


@pytest.mark.parametrize("query,status,code", [
    ("quality_status=great", 400, "VALIDATION_ERROR"),
    ("per_page=0", 400, "VALIDATION_ERROR"),
    ("per_page=100000", 400, "VALIDATION_ERROR"),
    ("page=abc", 400, "VALIDATION_ERROR"),
    ("order=sideways", 400, "VALIDATION_ERROR"),
    ("start_time=yesterday", 400, "VALIDATION_ERROR"),
    ("sensor_id=NOPE", 404, "SENSOR_NOT_FOUND"),
])
def test_readings_reject_bad_queries(client, code_of, seed, query, status, code):
    seed("S1", 5)
    response = client.get(f"/api/processing/readings?{query}")
    assert response.status_code == status and code_of(response) == code


def test_readings_empty_state_is_not_an_error(client):
    body = client.get("/api/processing/readings").get_json()
    assert body["success"] is True and body["data"] == [] and body["meta"]["total"] == 0


# -------------------------------------------------------------- current ----
def test_current_returns_newest_processed_reading_per_sensor(client, seed):
    seed("S1", 30)
    seed("S2", 20, seed_value=2)
    run(client)
    body = client.get("/api/processing/current").get_json()
    latest = {r["sensor_id"]: r["reading_id"] for r in body["data"]}
    assert latest == {"S1": "S1-29", "S2": "S2-19"}
    one = client.get("/api/processing/current?sensor_id=S1").get_json()["data"]
    assert [r["sensor_id"] for r in one] == ["S1"]


def test_current_empty_state(client):
    body = client.get("/api/processing/current").get_json()
    assert body["data"] == [] and body["message"] == "No processed readings available yet."


def test_current_unknown_sensor(client, code_of):
    assert code_of(client.get("/api/processing/current?sensor_id=NOPE")) == "SENSOR_NOT_FOUND"


# ---------------------------------------------------------------- stats ----
def test_stats_before_and_after_a_run(client, seed):
    seed("S1", 30)
    seed("S2", 20, seed_value=2)
    before = client.get("/api/processing/stats").get_json()["data"]
    assert before["raw_total"] == 50 and before["processed_total"] == 0
    assert before["unprocessed"] == 50 and before["last_processing_time"] is None
    run(client)
    after = client.get("/api/processing/stats").get_json()["data"]
    assert after["processed_total"] == 50 and after["unprocessed"] == 0
    assert sum(after["by_quality_status"].values()) == 50
    assert after["processed_per_sensor"] == {"S1": 30, "S2": 20}
    assert after["filter_states"] == 12
    assert after["last_processing_time"].endswith("Z")
    assert set(after["by_quality_status"]) == {"good", "suspect", "degraded", "poor"}


def test_stats_for_one_sensor(client, seed):
    seed("S1", 30)
    seed("S2", 20, seed_value=2)
    run(client)
    data = client.get("/api/processing/stats?sensor_id=S2").get_json()["data"]
    assert data["raw_total"] == 20 and data["processed_total"] == 20


def test_new_raw_readings_arriving_later_are_picked_up(client, seed):
    seed("S1", 30)
    run(client)
    seed("S1", 10, first=30)
    stats = client.get("/api/processing/stats").get_json()["data"]
    assert stats["unprocessed"] == 10
    assert run(client).get_json()["data"]["total_processed"] == 10