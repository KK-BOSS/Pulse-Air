from datetime import datetime, timedelta

import pytest

from database.db import db
from models import AirQualityReading, AQIRecord, ProcessedReading, Sensor
from services import aqi_service
from services.aqi_service import count_pending, run_aqi_calculation, run_until_done

T0 = datetime(2026, 1, 1, 0, 0, 0)
STEADY = dict(pm25=45.0, pm10=120.0, co=1.5, no2=30.0)       # sub-indices 75/114/73/38 -> AQI 114


def seed(sensor_id="S1", hours=20, per_hour=12, start=T0, status="good", flags=None,
         values=None, raw_pm25=None):
    """Processed readings: per_hour per hour for `hours` hours; returns the count."""
    values = values or STEADY
    if not Sensor.query.filter_by(sensor_id=sensor_id).first():
        db.session.add(Sensor(sensor_id=sensor_id, location=f"{sensor_id} site"))
        db.session.flush()
    n = hours * per_hour
    for i in range(n):
        ts = start + timedelta(seconds=i * (3600 // per_hour))
        raw = AirQualityReading(reading_id=f"{sensor_id}-{start:%d%H}-{i}", sensor_id=sensor_id,
                                timestamp=ts, pm25=1, pm10=1, co=1, no2=1, temperature=1, humidity=1)
        db.session.add(raw)
        db.session.flush()
        db.session.add(ProcessedReading(
            raw_reading_id=raw.id, reading_id=raw.reading_id, sensor_id=sensor_id, timestamp=ts,
            raw_pm25=raw_pm25 if raw_pm25 is not None else values["pm25"],
            filtered_pm25=values["pm25"], filtered_pm10=values["pm10"],
            filtered_co=values["co"], filtered_no2=values["no2"],
            quality_status=status, quality_flags=flags))
    db.session.commit()
    return n


def test_early_readings_are_insufficient_and_later_ones_valid(app):
    with app.app_context():
        n = seed(hours=20)
        summary = run_aqi_calculation()
        assert summary["calculated"] == n and summary["remaining"] == 0 and not summary["errors"]
        recs = AQIRecord.query.order_by(AQIRecord.timestamp).all()
        assert recs[0].calculation_status == "insufficient_data" and recs[0].overall_aqi is None
        valid = [r for r in recs if r.calculation_status == "valid"]
        assert valid and all(r.overall_aqi == 114 and r.aqi_category == "Moderate" for r in valid)
        assert all(r.dominant_pollutant == "pm10" for r in valid)
        # PM needs 16 hours of data: no valid AQI before the 16th hour
        assert min(r.timestamp for r in valid) >= T0 + timedelta(hours=15)
        assert summary["valid"] == len(valid) and summary["insufficient"] == n - len(valid)


def test_a_valid_record_stores_how_it_was_calculated(app):
    with app.app_context():
        seed(hours=20)
        run_aqi_calculation()
        last = AQIRecord.query.order_by(AQIRecord.timestamp.desc()).first()
        win = last.details["windows"]
        assert win["pm25"]["hours"] == 20 and win["pm25"]["window_hours"] == 24
        assert win["co"]["hours"] == 8 and win["co"]["window_hours"] == 8
        assert last.details["not_measured"] == ["so2", "o3", "nh3", "pb"]
        assert last.pollutants_available == ["pm25", "pm10", "no2", "co"]
        assert last.so2_sub_index is None


def test_second_run_does_nothing_and_creates_no_duplicates(app):
    with app.app_context():
        n = seed(hours=3)
        run_aqi_calculation()
        again = run_aqi_calculation()
        assert again["calculated"] == 0 and again["remaining"] == 0
        assert AQIRecord.query.count() == n


def test_new_processed_readings_continue_from_stored_history(app):
    with app.app_context():
        seed(hours=18)
        run_aqi_calculation()
        seed(hours=2, start=T0 + timedelta(hours=18))          # arrives later
        assert count_pending() == 24
        run_aqi_calculation()
        newest = AQIRecord.query.order_by(AQIRecord.timestamp.desc()).first()
        assert newest.calculation_status == "valid"
        assert newest.details["windows"]["pm25"]["hours"] == 20   # earlier hours were reused


def test_batches_limit_the_work_and_report_what_is_left(app):
    with app.app_context():
        n = seed(hours=3)
        part = run_aqi_calculation(batch_size=10)
        assert part["calculated"] == 10 and part["remaining"] == n - 10
        done = run_until_done(batch_size=10, max_batches=50)
        assert done["remaining"] == 0 and AQIRecord.query.count() == n


def test_batched_results_equal_one_big_run(app):
    with app.app_context():
        seed(hours=18)
        run_until_done(batch_size=7, max_batches=200)
        batched = [(r.timestamp, r.overall_aqi, r.calculation_status)
                   for r in AQIRecord.query.order_by(AQIRecord.timestamp)]
        AQIRecord.query.delete()
        db.session.commit()
        run_aqi_calculation(batch_size=5000)
        whole = [(r.timestamp, r.overall_aqi, r.calculation_status)
                 for r in AQIRecord.query.order_by(AQIRecord.timestamp)]
        assert batched == whole


def test_poor_rows_are_not_used_in_the_averages(app):
    with app.app_context():
        seed(hours=20, status="poor")
        run_aqi_calculation()
        assert AQIRecord.query.filter_by(calculation_status="valid").count() == 0
        assert AQIRecord.query.count() == 240                 # still recorded, as insufficient


def test_imputed_values_are_not_treated_as_measurements(app):
    with app.app_context():
        seed(hours=20, flags={"pm25": ["imputed"]})
        run_aqi_calculation()
        last = AQIRecord.query.order_by(AQIRecord.timestamp.desc()).first()
        assert last.pm25_sub_index is None and "pm25" not in last.pollutants_available
        assert last.calculation_status == "valid"             # pm10 + no2 + co still qualify
        assert last.pm10_sub_index == 114


def test_aqi_uses_filtered_values_not_raw(app):
    with app.app_context():
        seed(hours=20, raw_pm25=900.0)
        run_aqi_calculation()
        last = AQIRecord.query.order_by(AQIRecord.timestamp.desc()).first()
        assert last.pm25_sub_index == 75                      # from filtered 45, not raw 900


def test_sensors_are_calculated_separately(app):
    with app.app_context():
        seed("S1", hours=20)
        seed("S2", hours=20, values=dict(pm25=250.0, pm10=400.0, co=1.5, no2=30.0))
        run_aqi_calculation()
        s1 = AQIRecord.query.filter_by(sensor_id="S1").order_by(AQIRecord.timestamp.desc()).first()
        s2 = AQIRecord.query.filter_by(sensor_id="S2").order_by(AQIRecord.timestamp.desc()).first()
        assert s1.overall_aqi == 114 and s2.overall_aqi > 300


def test_single_sensor_run_and_unknown_sensor(app):
    with app.app_context():
        seed("S1", hours=2)
        seed("S2", hours=2)
        run_aqi_calculation("S1")
        assert AQIRecord.query.filter_by(sensor_id="S2").count() == 0
        assert count_pending("S2") == 24
        with pytest.raises(LookupError):
            run_aqi_calculation("NOPE")


def test_processed_data_is_never_modified(app):
    with app.app_context():
        seed(hours=3)
        before = [(p.id, p.filtered_pm25, p.quality_status, p.raw_pm25)
                  for p in ProcessedReading.query.order_by(ProcessedReading.id)]
        run_aqi_calculation()
        after = [(p.id, p.filtered_pm25, p.quality_status, p.raw_pm25)
                 for p in ProcessedReading.query.order_by(ProcessedReading.id)]
        assert before == after


def test_a_failure_in_one_sensor_rolls_back_only_that_sensor(app, monkeypatch):
    with app.app_context():
        seed("S1", hours=2)
        seed("S2", hours=2)
        real = aqi_service._build_record

        def flaky(row, *args, **kwargs):
            if row.sensor_id == "S2":
                raise RuntimeError("boom")
            return real(row, *args, **kwargs)

        monkeypatch.setattr(aqi_service, "_build_record", flaky)
        summary = run_aqi_calculation()
        assert "S2" in summary["errors"] and "S1" not in summary["errors"]
        assert AQIRecord.query.filter_by(sensor_id="S1").count() == 24
        assert AQIRecord.query.filter_by(sensor_id="S2").count() == 0
        assert summary["remaining"] == 24