import random
from datetime import datetime, timedelta

import pytest
from flask import Flask

from database.db import db
from models import AirQualityReading, FilterState, ProcessedReading, Sensor
from preprocessing.processor import ReadingProcessor
from services import preprocessing_service as svc

T0 = datetime(2026, 1, 1, 12, 0, 0)
BASE = {"pm25": 60.0, "pm10": 110.0, "co": 1.2, "no2": 40.0, "temperature": 28.0, "humidity": 55.0}
NOISE = {"pm25": 3.0, "pm10": 5.0, "co": 0.05, "no2": 2.0, "temperature": 0.2, "humidity": 1.0}
RAW_COLS = ("reading_id", "sensor_id", "pm25", "pm10", "co", "no2", "temperature", "humidity", "timestamp")


@pytest.fixture()
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        for sid in ("S1", "S2"):
            db.session.add(Sensor(sensor_id=sid, location=sid))
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def add_readings(sensor, start, n, seed=1, offset=0.0, interval=10):
    rng = random.Random(seed)
    for i in range(start, start + n):
        vals = {p: max(0.0, BASE[p] + offset + rng.gauss(0, NOISE[p])) for p in BASE}
        vals["humidity"] = min(100.0, vals["humidity"])
        db.session.add(AirQualityReading(
            reading_id=f"{sensor}-{i}", sensor_id=sensor,
            timestamp=T0 + timedelta(seconds=i * interval), **vals))
    db.session.commit()


def raw_snapshot():
    return [tuple(getattr(r, c) for c in RAW_COLS)
            for r in AirQualityReading.query.order_by(AirQualityReading.id)]


def processed(sensor):
    return (ProcessedReading.query.filter_by(sensor_id=sensor)
            .order_by(ProcessedReading.timestamp).all())


def test_processes_everything_and_leaves_raw_untouched(app):
    add_readings("S1", 0, 80)
    add_readings("S2", 0, 60, seed=2, offset=100)
    before = raw_snapshot()
    summary = svc.run_preprocessing()
    assert summary["total_processed"] == 140 and summary["remaining_unprocessed"] == 0
    assert raw_snapshot() == before                       # raw unchanged
    assert ProcessedReading.query.count() == 140
    assert AirQualityReading.query.count() == 140


def test_second_run_does_nothing(app):
    add_readings("S1", 0, 50)
    svc.run_preprocessing()
    summary = svc.run_preprocessing()
    assert summary["total_processed"] == 0 and ProcessedReading.query.count() == 50


def test_incremental_runs_match_one_big_run(app):
    # run A: all at once in one database state
    add_readings("S1", 0, 120)
    svc.run_preprocessing()
    one_go = [(p.filtered_pm25, p.quality_status) for p in processed("S1")]
    ProcessedReading.query.delete()
    FilterState.query.delete()
    db.session.commit()

    # run B: three separate runs, state restored from the database each time
    svc.run_preprocessing(batch_size=40)
    svc.run_preprocessing(batch_size=40)
    svc.run_preprocessing(batch_size=40)
    in_chunks = [(p.filtered_pm25, p.quality_status) for p in processed("S1")]
    assert in_chunks == one_go


def test_new_readings_continue_from_saved_filter_state(app):
    add_readings("S1", 0, 60)
    svc.run_preprocessing()
    state = FilterState.query.filter_by(sensor_id="S1", parameter="pm25").one()
    assert state.n_updates >= 59 and state.kalman_x is not None
    add_readings("S1", 60, 20)
    summary = svc.run_preprocessing()
    assert summary["sensors"]["S1"]["processed"] == 20
    assert ProcessedReading.query.filter_by(sensor_id="S1").count() == 80


def test_sensors_have_separate_filter_state(app):
    add_readings("S1", 0, 60, offset=0)
    add_readings("S2", 0, 60, seed=2, offset=100)
    svc.run_preprocessing()
    x1 = FilterState.query.filter_by(sensor_id="S1", parameter="pm25").one().kalman_x
    x2 = FilterState.query.filter_by(sensor_id="S2", parameter="pm25").one().kalman_x
    assert abs(x1 - 60) < 10 and abs(x2 - 160) < 10
    assert FilterState.query.count() == 12                # 2 sensors x 6 parameters


def test_batch_size_limits_work_and_reports_remaining(app):
    add_readings("S1", 0, 100)
    summary = svc.run_preprocessing(batch_size=30)
    assert summary["total_processed"] == 30 and summary["remaining_unprocessed"] == 70


def test_sensor_filter(app):
    add_readings("S1", 0, 20)
    add_readings("S2", 0, 20, seed=2)
    summary = svc.run_preprocessing(sensor_id="S2")
    assert list(summary["sensors"]) == ["S2"]
    assert svc.count_unprocessed("S1") == 20


def test_late_arrival_is_recorded_not_lost_and_filter_not_rewound(app):
    add_readings("S1", 10, 40)                            # t = 100s .. 490s
    svc.run_preprocessing()
    x_before = FilterState.query.filter_by(sensor_id="S1", parameter="pm25").one().kalman_x
    add_readings("S1", 0, 5, seed=5)                      # older than processed data
    summary = svc.run_preprocessing()
    assert summary["total_late_arrival"] == 5 and summary["remaining_unprocessed"] == 0
    late = ProcessedReading.query.filter_by(reading_id="S1-0").one()
    assert late.filtered_pm25 is None and late.quality_status == "poor"
    assert late.quality_flags == {"_reading": ["late_arrival"]}
    assert late.raw_pm25 is not None
    x_after = FilterState.query.filter_by(sensor_id="S1", parameter="pm25").one().kalman_x
    assert x_after == x_before


def test_spike_and_missing_are_flagged_in_database(app):
    add_readings("S1", 0, 60)
    spike = AirQualityReading.query.filter_by(reading_id="S1-40").one()
    spike.pm25 = 900.0
    db.session.commit()
    svc.run_preprocessing()
    row = ProcessedReading.query.filter_by(reading_id="S1-40").one()
    assert "outlier" in row.quality_flags["pm25"] and row.raw_pm25 == 900.0
    assert row.quality_status == "suspect" and row.filtered_pm25 < 200


def test_large_time_gap_is_flagged(app):
    add_readings("S1", 0, 30)
    add_readings("S1", 400, 10)                           # 1h+ later
    svc.run_preprocessing()
    row = ProcessedReading.query.filter_by(reading_id="S1-400").one()
    assert "gap_before" in row.quality_flags["_reading"]
    assert "gap_reset" in row.quality_flags["pm25"]


def test_failure_in_one_sensor_rolls_back_only_that_sensor(app, monkeypatch):
    add_readings("S1", 0, 30)
    add_readings("S2", 0, 30, seed=2)
    original = ReadingProcessor.process_batch

    def flaky(self, sensor_id, points):
        if sensor_id == "S2":
            raise RuntimeError("boom")
        return original(self, sensor_id, points)

    monkeypatch.setattr(ReadingProcessor, "process_batch", flaky)
    summary = svc.run_preprocessing()
    assert "S2" in summary["errors"] and "S1" in summary["sensors"]
    assert ProcessedReading.query.filter_by(sensor_id="S2").count() == 0
    assert FilterState.query.filter_by(sensor_id="S2").count() == 0
    assert ProcessedReading.query.filter_by(sensor_id="S1").count() == 30
    assert svc.count_unprocessed("S2") == 30              # can be retried later
    