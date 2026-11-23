"""Schema tests for the processed-data tables (own in-memory app)."""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError

from database.db import db
from models import AirQualityReading, FilterState, ProcessedReading, Sensor

T = datetime(2026, 1, 1, 12, 0, 0)


@pytest.fixture()
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        db.session.add(Sensor(sensor_id="S1", location="Lab"))
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def add_raw(rid="R1", ts=T, sensor="S1"):
    raw = AirQualityReading(reading_id=rid, sensor_id=sensor, pm25=50, pm10=90, co=1,
                            no2=30, temperature=25, humidity=50, timestamp=ts)
    db.session.add(raw)
    db.session.commit()
    return raw


def processed_for(raw, **overrides):
    fields = dict(raw_reading_id=raw.id, reading_id=raw.reading_id, sensor_id=raw.sensor_id,
                  timestamp=raw.timestamp, raw_pm25=50.0, filtered_pm25=49.2,
                  quality_status="good", quality_flags={})
    fields.update(overrides)
    return ProcessedReading(**fields)


def test_processed_row_is_stored_separately_and_raw_is_unchanged(app):
    raw = add_raw()
    before = (raw.pm25, raw.pm10, raw.co, raw.no2, raw.temperature, raw.humidity)
    db.session.add(processed_for(raw))
    db.session.commit()
    db.session.refresh(raw)
    assert (raw.pm25, raw.pm10, raw.co, raw.no2, raw.temperature, raw.humidity) == before
    row = ProcessedReading.query.one()
    assert row.raw_pm25 == 50.0 and row.filtered_pm25 == 49.2
    assert row.raw_reading.reading_id == "R1"
    assert row.filtered_pm10 is None                       # filtered may be NULL


def test_same_raw_reading_cannot_be_processed_twice(app):
    raw = add_raw()
    db.session.add(processed_for(raw))
    db.session.commit()
    db.session.add(processed_for(raw))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_processed_row_needs_a_real_raw_reading(app):
    db.session.add(ProcessedReading(raw_reading_id=999, reading_id="X", sensor_id="S1",
                                    timestamp=T, quality_status="good"))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_unknown_sensor_is_rejected(app):
    raw = add_raw()
    db.session.add(processed_for(raw, sensor_id="NOPE"))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_invalid_quality_status_is_rejected(app):
    raw = add_raw()
    db.session.add(processed_for(raw, quality_status="great"))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_raw_row_with_processed_child_cannot_be_deleted(app):
    raw = add_raw()
    db.session.add(processed_for(raw))
    db.session.commit()
    db.session.delete(raw)
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_filter_state_is_unique_per_sensor_and_parameter(app):
    db.session.add(FilterState(sensor_id="S1", parameter="pm25", n_updates=1))
    db.session.commit()
    db.session.add(FilterState(sensor_id="S1", parameter="pm25", n_updates=2))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    db.session.add(FilterState(sensor_id="S1", parameter="pm10", n_updates=1))
    db.session.commit()
    assert FilterState.query.count() == 2


def test_filter_state_rejects_negative_counters(app):
    db.session.add(FilterState(sensor_id="S1", parameter="pm25", n_updates=-1))
    with pytest.raises(IntegrityError):
        db.session.commit()


def test_to_dict_shape(app):
    raw = add_raw()
    db.session.add(processed_for(raw, quality_flags={"pm25": ["outlier"]}, quality_status="suspect"))
    db.session.commit()
    d = ProcessedReading.query.one().to_dict()
    assert d["raw"]["pm25"] == 50.0 and d["filtered"]["pm25"] == 49.2
    assert d["quality_flags"] == {"pm25": ["outlier"]} and d["timestamp"].endswith("Z")