"""Per-source pipeline settings: hourly archive stations vs. the fast simulator.

Archive stations report one reading per hour. With the simulator's settings the Kalman filter
would restart at every reading and no AQI could ever be valid. These tests check that each
kind of sensor is processed with its own settings, and that nothing changes for simulated sensors.
"""
import json
from datetime import datetime, timedelta

import pytest

from database.db import db
from models import AirQualityReading, AQIRecord, ProcessedReading, Sensor
from services import aqi_service, preprocessing_service as prep

T0 = datetime(2026, 1, 1, 0, 0, 0)


def seed(sensor_id, source, hours=30, last_overrides=None):
    """Hourly readings with a small, deterministic variation (so no value is perfectly constant)."""
    db.session.add(Sensor(sensor_id=sensor_id, location=f"{sensor_id} site", source=source))
    db.session.flush()
    for i in range(hours):
        values = dict(pm25=45.0 + i % 3, pm10=120.0 + i % 4, co=1.5 + 0.05 * (i % 3),
                      no2=30.0 + i % 2, temperature=25.0 + 0.1 * (i % 3), humidity=60.0 + 0.5 * (i % 2))
        if i == hours - 1 and last_overrides:
            values.update(last_overrides)
        db.session.add(AirQualityReading(
            reading_id=f"{sensor_id}-{i}", sensor_id=sensor_id,
            timestamp=T0 + timedelta(hours=i), **values))
    db.session.commit()


def processed(sensor_id):
    return (ProcessedReading.query.filter_by(sensor_id=sensor_id)
            .order_by(ProcessedReading.timestamp).all())


def flags_text(rows):
    return [json.dumps(r.quality_flags or {}) for r in rows]


# ---------------------------------------------------------------- settings --
def test_simulated_sensors_keep_the_existing_settings(app):
    with app.app_context():
        s = prep.source_settings("simulated")
        assert s["max_gap_seconds"] == app.config["PREPROCESSING_MAX_GAP_SECONDS"]
        assert s["outlier_window"] == app.config["PREPROCESSING_OUTLIER_WINDOW"]
        assert s["kalman_params"] is None and s["saturation_limits"] == {}


def test_an_unknown_source_falls_back_to_the_simulated_settings(app):
    with app.app_context():
        assert prep.source_settings("something-else") == prep.source_settings("simulated")


def test_archive_stations_get_hourly_settings(app):
    with app.app_context():
        s = prep.source_settings("cpcb_historical")
        assert s["max_gap_seconds"] == 3 * 3600
        assert s["saturation_limits"] == {"pm25": 990.0, "pm10": 990.0}
        assert set(s["kalman_params"]) == set(prep.PARAMETERS)
        q, r = s["kalman_params"]["pm25"]
        assert q > 0 and r > 0


def test_min_readings_per_hour_depends_on_the_source(app):
    with app.app_context():
        db.session.add_all([Sensor(sensor_id="SIM-X", location="x"),
                            Sensor(sensor_id="ARC-X", location="x", source="cpcb_historical")])
        db.session.commit()
        assert aqi_service._min_readings_for("SIM-X") == app.config["AQI_MIN_READINGS_PER_HOUR"]
        assert aqi_service._min_readings_for("ARC-X") == 1
        assert aqi_service._min_readings_for("UNKNOWN") == app.config["AQI_MIN_READINGS_PER_HOUR"]


# ------------------------------------------------- hourly data is processed --
def test_hourly_archive_readings_do_not_restart_the_filter_every_hour(app):
    with app.app_context():
        seed("ARC-1", "cpcb_historical")
        seed("SIM-1", "simulated")
        assert prep.run_until_done()["errors"] == {}
        archive, simulated = flags_text(processed("ARC-1")), flags_text(processed("SIM-1"))
        assert sum("gap_reset" in t for t in archive) == 0
        # with the simulator's 5-minute gap limit, hourly data restarts the filter again and again
        assert sum("gap_reset" in t for t in simulated) > 0


# --------------------------------------------------------------- saturation --
def test_a_saturated_value_is_flagged_and_kept_out_of_the_filtered_value(app):
    with app.app_context():
        seed("ARC-1", "cpcb_historical", last_overrides={"pm25": 998.8, "pm10": 995.0})
        assert prep.run_until_done()["errors"] == {}
        last = processed("ARC-1")[-1]
        assert last.raw_pm25 == 998.8 and last.raw_pm10 == 995.0      # raw value is untouched
        assert "saturated" in last.quality_flags["pm25"]
        assert "saturated" in last.quality_flags["pm10"]
        assert last.filtered_pm25 is None or last.filtered_pm25 < 200  # the cap did not enter the filter


def test_the_saturation_rule_does_not_apply_to_simulated_sensors(app):
    with app.app_context():
        seed("SIM-1", "simulated", last_overrides={"pm25": 998.8})
        prep.run_until_done()
        assert "saturated" not in json.dumps(processed("SIM-1")[-1].quality_flags or {})


def test_missing_raw_values_are_processed_without_errors_and_never_become_zero(app):
    with app.app_context():
        seed("ARC-1", "cpcb_historical", last_overrides={"pm25": None})
        result = prep.run_until_done()
        assert result["errors"] == {} and result["total_processed"] == 30
        last = processed("ARC-1")[-1]
        assert last.raw_pm25 is None
        assert last.filtered_pm25 != 0.0


# ---------------------------------------------------------------------- AQI --
def test_hourly_archive_data_can_produce_a_valid_aqi_and_the_same_data_from_a_simulator_cannot(app):
    with app.app_context():
        seed("ARC-1", "cpcb_historical")
        seed("SIM-1", "simulated")
        assert prep.run_until_done()["errors"] == {}
        assert aqi_service.run_until_done()["errors"] == {}

        archive = AQIRecord.query.filter_by(sensor_id="ARC-1").order_by(AQIRecord.timestamp).all()
        assert len(archive) == 30 and archive[-1].calculation_status == "valid"
        assert 100 <= archive[-1].overall_aqi <= 130            # PM10 about 120 ug/m3 -> Moderate
        assert archive[-1].dominant_pollutant == "pm10"
        assert archive[0].calculation_status == "insufficient_data"   # not enough hours yet

        simulated = AQIRecord.query.filter_by(sensor_id="SIM-1").all()
        assert simulated and all(r.calculation_status == "insufficient_data" for r in simulated)
