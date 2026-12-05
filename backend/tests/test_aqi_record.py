from datetime import datetime, timedelta

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from database.db import db
from models import AirQualityReading, AQIRecord, ProcessedReading, Sensor

T0 = datetime(2026, 1, 1, 12, 0, 0)


def make_processed(sensor_id="S1", n=1):
    """A sensor with n raw + processed readings; returns the processed ids."""
    if not Sensor.query.filter_by(sensor_id=sensor_id).first():
        db.session.add(Sensor(sensor_id=sensor_id, location="Lab"))
        db.session.flush()
    ids = []
    for i in range(n):
        ts = T0 + timedelta(seconds=10 * i)
        raw = AirQualityReading(reading_id=f"{sensor_id}-{i}", sensor_id=sensor_id, timestamp=ts,
                                pm25=50, pm10=90, co=1.2, no2=30, temperature=25, humidity=50)
        db.session.add(raw)
        db.session.flush()
        proc = ProcessedReading(raw_reading_id=raw.id, reading_id=raw.reading_id,
                                sensor_id=sensor_id, timestamp=ts, filtered_pm25=50,
                                filtered_pm10=90, filtered_co=1.2, filtered_no2=30,
                                quality_status="good")
        db.session.add(proc)
        db.session.flush()
        ids.append(proc.id)
    db.session.commit()
    return ids


def valid_record(processed_id, **overrides):
    values = dict(processed_reading_id=processed_id, sensor_id="S1", timestamp=T0,
                  pm25_sub_index=75, pm10_sub_index=114, co_sub_index=73, no2_sub_index=38,
                  overall_aqi=114, aqi_category="Moderate", dominant_pollutant="pm10",
                  calculation_status="valid", pollutants_available=["pm25", "pm10", "co", "no2"])
    values.update(overrides)
    return AQIRecord(**values)


def insufficient_record(processed_id, **overrides):
    values = dict(processed_reading_id=processed_id, sensor_id="S1", timestamp=T0,
                  calculation_status="insufficient_data", pm25_sub_index=75)
    values.update(overrides)
    return AQIRecord(**values)


def commit_fails(record):
    db.session.add(record)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_valid_record_round_trips(app):
    with app.app_context():
        (pid,) = make_processed()
        db.session.add(valid_record(pid, details={"note": "x"}))
        db.session.commit()
        row = AQIRecord.query.one()
        data = row.to_dict()
        assert data["overall_aqi"] == 114 and data["aqi_category"] == "Moderate"
        assert data["dominant_pollutant"] == "pm10" and data["calculation_status"] == "valid"
        assert data["sub_indices"]["pm10"] == 114
        assert data["pollutants_available"] == ["pm25", "pm10", "co", "no2"]
        assert data["details"] == {"note": "x"}
        assert data["timestamp"].endswith("Z") and data["created_at"].endswith("Z")
        assert row.processed_reading.id == pid


def test_unmeasured_pollutants_stay_null_never_zero(app):
    with app.app_context():
        (pid,) = make_processed()
        db.session.add(valid_record(pid))
        db.session.commit()
        sub = AQIRecord.query.one().to_dict()["sub_indices"]
        assert sub["so2"] is None and sub["o3"] is None
        assert sub["nh3"] is None and sub["pb"] is None


def test_insufficient_record_has_no_aqi(app):
    with app.app_context():
        (pid,) = make_processed()
        db.session.add(insufficient_record(pid))
        db.session.commit()
        data = AQIRecord.query.one().to_dict()
        assert data["calculation_status"] == "insufficient_data"
        assert data["overall_aqi"] is None and data["aqi_category"] is None
        assert data["dominant_pollutant"] is None
        assert data["sub_indices"]["pm25"] == 75          # partial sub-indices may be kept


def test_same_processed_reading_cannot_be_calculated_twice(app):
    with app.app_context():
        (pid,) = make_processed()
        db.session.add(valid_record(pid))
        db.session.commit()
        commit_fails(valid_record(pid))
        assert AQIRecord.query.count() == 1


def test_valid_status_requires_an_aqi_category_and_dominant_pollutant(app):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, overall_aqi=None))
        commit_fails(valid_record(pid, aqi_category=None))
        commit_fails(valid_record(pid, dominant_pollutant=None))


def test_insufficient_status_must_not_carry_an_aqi(app):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(insufficient_record(pid, overall_aqi=50))
        commit_fails(insufficient_record(pid, aqi_category="Good"))
        commit_fails(insufficient_record(pid, dominant_pollutant="pm25"))


@pytest.mark.parametrize("aqi", [-1, 501])
def test_aqi_must_be_between_0_and_500(app, aqi):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, overall_aqi=aqi))


def test_aqi_boundaries_0_and_500_are_allowed(app):
    with app.app_context():
        pids = make_processed(n=2)
        db.session.add(valid_record(pids[0], overall_aqi=0, aqi_category="Good"))
        db.session.add(valid_record(pids[1], overall_aqi=500, aqi_category="Severe",
                                    timestamp=T0 + timedelta(seconds=10)))
        db.session.commit()
        assert AQIRecord.query.count() == 2


@pytest.mark.parametrize("column", ["pm25_sub_index", "no2_sub_index", "pb_sub_index"])
def test_sub_index_must_be_between_0_and_500(app, column):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, **{column: 501}))
        commit_fails(valid_record(pid, **{column: -1}))


def test_unknown_status_is_rejected(app):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, calculation_status="maybe"))


def test_status_is_required(app):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, calculation_status=None))


def test_unknown_sensor_is_rejected(app):
    with app.app_context():
        (pid,) = make_processed()
        commit_fails(valid_record(pid, sensor_id="NOPE"))


def test_unknown_processed_reading_is_rejected(app):
    with app.app_context():
        make_processed()
        commit_fails(valid_record(9999))


def test_a_processed_reading_with_an_aqi_cannot_be_deleted(app):
    with app.app_context():
        (pid,) = make_processed()
        db.session.add(valid_record(pid))
        db.session.commit()
        with pytest.raises(IntegrityError):
            db.session.execute(ProcessedReading.__table__.delete().where(ProcessedReading.id == pid))
            db.session.commit()
        db.session.rollback()
        assert AQIRecord.query.count() == 1


def test_indexes_exist(app):
    with app.app_context():
        indexes = {i["name"]: i["column_names"] for i in inspect(db.engine).get_indexes("aqi_records")}
        assert indexes["ix_aqi_records_sensor_timestamp"] == ["sensor_id", "timestamp"]
        assert indexes["ix_aqi_records_timestamp"] == ["timestamp"]


def test_history_for_one_sensor_is_kept_in_time_order(app):
    with app.app_context():
        pids = make_processed(n=3)
        for i, pid in enumerate(pids):
            db.session.add(valid_record(pid, timestamp=T0 + timedelta(seconds=10 * i),
                                        overall_aqi=100 + i, aqi_category="Satisfactory" if i == 0 else "Moderate"))
        db.session.commit()
        rows = AQIRecord.query.filter_by(sensor_id="S1").order_by(AQIRecord.timestamp).all()
        assert [r.overall_aqi for r in rows] == [100, 101, 102]