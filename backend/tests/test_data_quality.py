from datetime import datetime, timedelta

import pytest

from preprocessing.data_quality import (
    DEGRADED, GAP_RESET, GOOD, IMPUTED, INVALID, LEVEL_SHIFT, MISSING, OUTLIER,
    POOR, SUSPECT, RawPoint, clean_value, order_and_check, reading_status,
)

T0 = datetime(2026, 1, 1, 12, 0, 0)


def pt(rid, seconds):
    return RawPoint(rid, T0 + timedelta(seconds=seconds), {"pm25": 10.0})


@pytest.mark.parametrize("raw,expected,flag", [
    (12.5, 12.5, None),
    (0, 0.0, None),                       # zero is a real value, not missing
    (None, None, MISSING),
    (float("nan"), None, INVALID),
    (float("inf"), None, INVALID),
    ("12", None, INVALID),
    (True, None, INVALID),
])
def test_clean_value(raw, expected, flag):
    assert clean_value(raw) == (expected, flag)


def test_readings_are_sorted_chronologically():
    kept, issues = order_and_check([pt("c", 20), pt("a", 0), pt("b", 10)], 60)
    assert [p.reading_id for p in kept] == ["a", "b", "c"]
    assert issues == []


def test_duplicate_timestamp_keeps_first_and_reports_second():
    kept, issues = order_and_check([pt("a", 0), pt("b", 0), pt("c", 10)], 60)
    assert [p.reading_id for p in kept] == ["a", "c"]
    assert [(i.reading_id, i.kind) for i in issues] == [("b", "duplicate_timestamp")]


def test_large_gap_is_reported_on_the_reading_after_it():
    kept, issues = order_and_check([pt("a", 0), pt("b", 10), pt("c", 500)], 60)
    assert len(kept) == 3
    assert [(i.reading_id, i.kind, i.detail) for i in issues] == [("c", "gap_before", 490.0)]


def test_status_good():
    assert reading_status({"pm25": [], "pm10": []}, 2) == GOOD


def test_status_suspect_for_outlier_but_level_shift_is_a_real_change():
    assert reading_status({"pm25": [OUTLIER], "pm10": []}, 6) == SUSPECT
    assert reading_status({"pm25": [LEVEL_SHIFT]}, 6) == GOOD      # flagged, not suspect

def test_status_degraded_for_imputed_or_reset():
    assert reading_status({"pm25": [MISSING, IMPUTED]}, 6) == DEGRADED
    assert reading_status({"pm25": [GAP_RESET]}, 6) == DEGRADED


def test_status_poor_when_half_the_parameters_have_no_measurement():
    flags = {"a": [MISSING], "b": [INVALID], "c": [], "d": []}
    assert reading_status(flags, 4) == POOR


def test_degraded_outranks_suspect():
    assert reading_status({"pm25": [OUTLIER], "pm10": [IMPUTED]}, 6) == DEGRADED