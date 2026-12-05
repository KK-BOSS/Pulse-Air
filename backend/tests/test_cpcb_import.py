import hashlib
import os
import time
from datetime import datetime

import pytest

from database.db import db
from models import AirQualityReading, Sensor
from services import cpcb_import_service as svc

HEADER = ("Timestamp,PM2.5 (µg/m³),PM10 (µg/m³),NO (µg/m³),NO2 (µg/m³),CO (mg/m³),"
          "AT (°C),RH (%),BP (mmHg)\n")
# order: Timestamp, PM2.5, PM10, NO, NO2, CO, AT, RH, BP


def write_csv(folder, site=301, year=2020, rows=(), name=None):
    path = folder / (name or f"Raw_Data_{year}_site_{site}_anand_vihar_delhi_dpcc_1Hr.csv")
    path.write_text(HEADER + "".join(rows), encoding="utf-8")
    return path


def row(ts, pm25="50.0", pm10="120.0", no2="30.0", co="1.5", at="20.0", rh="60.0"):
    return f"{ts},{pm25},{pm10},NA,{no2},{co},{at},{rh},980.0\n"


def run(folder, site=301, dry_run=False):
    return svc.import_station(svc.find_files(folder, [site]), site, dry_run=dry_run)


def readings(sensor_id="CPCB-ANAND-VIHAR"):
    return (AirQualityReading.query.filter_by(sensor_id=sensor_id)
            .order_by(AirQualityReading.timestamp).all())


def test_ist_timestamps_are_stored_as_utc(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00"), row("2020-01-01 01:00:00")])
    with app.app_context():
        run(tmp_path)
        first, second = readings()
        assert first.timestamp == datetime(2019, 12, 31, 18, 30)
        assert second.timestamp == datetime(2019, 12, 31, 19, 30)
        assert first.reading_id == "CPCB-ANAND-VIHAR-201912311830"


def test_values_are_stored_unchanged_and_missing_values_are_null_not_zero(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00", pm25="NA", co="0.0")])
    with app.app_context():
        run(tmp_path)
        (r,) = readings()
        assert r.pm25 is None                       # missing is NULL, never 0
        assert r.co == 0.0                          # a real zero stays a zero
        assert (r.pm10, r.no2, r.temperature, r.humidity) == (120.0, 30.0, 20.0, 60.0)


def test_rows_where_everything_is_missing_are_skipped(app, tmp_path):
    empty = "2020-01-01 01:00:00,NA,NA,NA,NA,NA,NA,NA,NA\n"
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00"), empty])
    with app.app_context():
        report = run(tmp_path)
        assert report.inserted == 1 and report.skipped_all_missing == 1
        assert len(readings()) == 1


def test_the_archive_sensor_is_created_with_source_and_location(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00")])
    with app.app_context():
        run(tmp_path)
        sensor = Sensor.query.filter_by(sensor_id="CPCB-ANAND-VIHAR").one()
        assert sensor.source == "cpcb_historical" and "Anand Vihar" in sensor.location


def test_importing_twice_adds_nothing_and_never_rewrites_stored_values(app, tmp_path):
    path = write_csv(tmp_path, rows=[row("2020-01-01 00:00:00", pm25="50.0")])
    with app.app_context():
        run(tmp_path)
        path.write_text(HEADER + row("2020-01-01 00:00:00", pm25="999.0"), encoding="utf-8")
        report = run(tmp_path)
        assert report.inserted == 0 and report.skipped_existing == 1
        assert [r.pm25 for r in readings()] == [50.0]   # raw data was not overwritten


def test_values_the_database_cannot_hold_become_null_and_are_counted(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00", pm25="-3.0", rh="130.0")])
    with app.app_context():
        report = run(tmp_path)
        (r,) = readings()
        assert r.pm25 is None and r.humidity is None
        assert report.invalid_to_null == {"pm25": 1, "humidity": 1}


def test_duplicate_timestamps_in_the_files_keep_the_first_row(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00", pm25="50.0"), row("2020-01-01 00:00:00", pm25="70.0")])
    with app.app_context():
        report = run(tmp_path)
        assert report.duplicate_timestamps == 1
        assert [r.pm25 for r in readings()] == [50.0]


def test_a_dry_run_writes_nothing(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00")])
    with app.app_context():
        report = run(tmp_path, dry_run=True)
        assert report.inserted == 1
        assert AirQualityReading.query.count() == 0 and Sensor.query.count() == 0


def test_it_refuses_to_mix_archive_data_into_a_simulated_sensor(app, tmp_path):
    write_csv(tmp_path, rows=[row("2020-01-01 00:00:00")])
    with app.app_context():
        db.session.add(Sensor(sensor_id="CPCB-ANAND-VIHAR", location="x"))   # default source: simulated
        db.session.commit()
        with pytest.raises(svc.ImportError_):
            run(tmp_path)
        assert AirQualityReading.query.count() == 0


def test_several_yearly_files_are_merged_in_time_order(app, tmp_path):
    write_csv(tmp_path, year=2021, rows=[row("2021-01-01 00:00:00")])
    write_csv(tmp_path, year=2020, rows=[row("2020-12-31 23:00:00")])
    with app.app_context():
        report = run(tmp_path)
        assert report.files == 2 and report.inserted == 2
        first, second = readings()
        assert first.timestamp < second.timestamp


def test_the_csv_files_are_never_modified(app, tmp_path):
    path = write_csv(tmp_path, rows=[row("2020-01-01 00:00:00")])
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    with app.app_context():
        run(tmp_path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_find_files_takes_the_newest_copy_and_ignores_other_stations(tmp_path):
    old = write_csv(tmp_path, name="a-Raw_Data_2020_site_301_anand_vihar_delhi_dpcc_1Hr.csv")
    new = write_csv(tmp_path, name="b-Raw_Data_2020_site_301_anand_vihar_delhi_dpcc_1Hr.csv")
    os.utime(old, (time.time() - 100, time.time() - 100))
    write_csv(tmp_path, name="Raw_Data_2020_site_999_somewhere_1Hr.csv")
    found = svc.find_files(tmp_path)
    assert found == {(301, 2020): new}


def test_unknown_site_and_missing_folder_are_clear_errors(app, tmp_path):
    with app.app_context():
        with pytest.raises(svc.ImportError_):
            svc.import_station({}, 12345)
        with pytest.raises(svc.ImportError_):
            svc.import_station({}, 301)                       # no files for a known site
    with pytest.raises(svc.ImportError_):
        svc.find_files(tmp_path / "does-not-exist")


def test_a_sensor_registered_normally_stays_simulated(app):
    with app.app_context():
        db.session.add(Sensor(sensor_id="SIM-009", location="x"))
        db.session.commit()
        assert Sensor.query.filter_by(sensor_id="SIM-009").one().source == "simulated"
