from datetime import datetime, timedelta

import pytest

from aqi.windowing import RollingHourlyAverager

T0 = datetime(2026, 1, 1, 0, 0, 0)          # on the hour


def feed(avg, hours, per_hour=60, value=None, start=T0):
    """per_hour readings in each hour; returns the timestamp of the last reading."""
    last = start
    for h in range(hours):
        for i in range(per_hour):
            last = start + timedelta(hours=h, seconds=i * (3600 // per_hour))
            avg.add(last, value or {"pm25": 50.0, "pm10": 100.0, "no2": 30.0, "co": 1.0})
    return last


def test_hours_of_data_and_average_for_a_steady_signal():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    last = feed(avg, 3)
    snap = avg.snapshot(last)
    assert snap["pm25"].hours == 3 and snap["pm25"].concentration == pytest.approx(50.0)
    assert snap["co"].hours == 3


def test_average_is_the_mean_of_hourly_means_not_of_readings():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    for i in range(360):                                   # hour 0: 360 readings of 10
        avg.add(T0 + timedelta(seconds=10 * i), {"pm25": 10.0})
    for i in range(36):                                    # hour 1: 36 readings of 30
        avg.add(T0 + timedelta(hours=1, seconds=100 * i), {"pm25": 30.0})
    snap = avg.snapshot(T0 + timedelta(hours=1, seconds=3500))
    assert snap["pm25"].concentration == pytest.approx(20.0)      # not ~12.7
    assert snap["pm25"].hours == 2


def test_an_hour_with_too_few_readings_does_not_count():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    for i in range(5):
        avg.add(T0 + timedelta(minutes=i), {"pm25": 80.0})
    snap = avg.snapshot(T0 + timedelta(minutes=5))
    assert snap["pm25"].hours == 0 and snap["pm25"].concentration is None
    avg.add(T0 + timedelta(minutes=6), {"pm25": 80.0})
    assert avg.snapshot(T0 + timedelta(minutes=6))["pm25"].hours == 1


def test_pm_window_is_24_hours_and_co_window_is_8_hours():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    last = feed(avg, 30)
    snap = avg.snapshot(last)
    assert snap["pm25"].hours == 24 and snap["no2"].hours == 24
    assert snap["co"].hours == 8


def test_old_hours_leave_the_window():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    feed(avg, 10, value={"pm25": 200.0})                   # hours 0-9 at 200
    last = feed(avg, 24, value={"pm25": 20.0}, start=T0 + timedelta(hours=10))
    snap = avg.snapshot(last)
    assert snap["pm25"].hours == 24
    assert snap["pm25"].concentration == pytest.approx(20.0)   # the 200s are out


def test_missing_values_are_skipped_per_pollutant():
    avg = RollingHourlyAverager(min_readings_per_hour=6)
    for i in range(60):
        avg.add(T0 + timedelta(minutes=i), {"pm25": 40.0, "pm10": None})
    snap = avg.snapshot(T0 + timedelta(minutes=59))
    assert snap["pm25"].hours == 1
    assert snap["pm10"].hours == 0 and snap["pm10"].concentration is None


def test_unknown_pollutants_are_ignored():
    avg = RollingHourlyAverager(min_readings_per_hour=1)
    avg.add(T0, {"pm25": 40.0, "xyz": 5.0})
    assert "xyz" not in avg.snapshot(T0)


def test_out_of_order_readings_are_rejected():
    avg = RollingHourlyAverager()
    avg.add(T0 + timedelta(minutes=5), {"pm25": 1.0})
    with pytest.raises(ValueError):
        avg.add(T0, {"pm25": 1.0})
    with pytest.raises(ValueError):
        avg.snapshot(T0)


def test_no_look_ahead_future_readings_do_not_change_earlier_snapshots():
    a, b = RollingHourlyAverager(), RollingHourlyAverager()
    for avg in (a, b):
        feed(avg, 2, value={"pm25": 50.0})
    t = T0 + timedelta(hours=1, seconds=3599)
    before = a.snapshot(t)
    b.add(T0 + timedelta(hours=2), {"pm25": 900.0})        # a later, very different reading
    assert before["pm25"] == a.snapshot(t)["pm25"]


def test_minimum_readings_must_be_positive():
    with pytest.raises(ValueError):
        RollingHourlyAverager(min_readings_per_hour=0)
        