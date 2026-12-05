import math

import pytest

from aqi.breakpoints import load_breakpoints
from aqi.sub_index import (INVALID, MISSING, OK, calculate_sub_index,
                           round_concentration)

TABLE = load_breakpoints()


def sub(pollutant, value):
    return calculate_sub_index(TABLE.spec(pollutant), value)


# (concentration, expected sub-index) pairs: band edges plus hand-computed interior points
PM25 = [(0, 0), (30, 50), (31, 51), (45, 75), (60, 100), (61, 101), (90, 200), (91, 201),
        (100, 232), (120, 300), (121, 301), (250, 400)]
PM10 = [(0, 0), (50, 50), (51, 51), (75, 75), (100, 100), (101, 101), (250, 200),
        (251, 201), (350, 300), (351, 301), (430, 400)]
NO2 = [(0, 0), (40, 50), (41, 51), (80, 100), (81, 101), (180, 200), (181, 201),
       (280, 300), (281, 301), (400, 400)]
CO = [(0, 0), (1.0, 50), (1.1, 51), (2.0, 100), (2.1, 101), (5.0, 137), (10, 200),
      (17, 300), (34, 400)]


@pytest.mark.parametrize("pollutant, cases", [("pm25", PM25), ("pm10", PM10),
                                              ("no2", NO2), ("co", CO)])
def test_sub_index_values(pollutant, cases):
    for concentration, expected in cases:
        result = sub(pollutant, concentration)
        assert result.status == OK
        assert result.sub_index == expected, f"{pollutant} {concentration}"


def test_boundary_values_pm25_between_categories():
    assert sub("pm25", 60).category == "Satisfactory" and sub("pm25", 60).sub_index == 100
    assert sub("pm25", 61).category == "Moderate" and sub("pm25", 61).sub_index == 101
    assert sub("pm25", 250).category == "Very Poor"


def test_concentration_in_a_printed_gap_is_rounded_into_a_band():
    assert sub("pm25", 30.4).sub_index == 50          # rounds to 30
    assert sub("pm25", 30.5).sub_index == 51          # half-up rounds to 31
    assert sub("co", 1.04).sub_index == 50            # rounds to 1.0
    assert sub("co", 1.05).sub_index == 51            # rounds to 1.1
    assert sub("co", 1.05).concentration == 1.1


def test_rounding_is_half_up_not_bankers():
    assert round_concentration(0.5, 0) == 1.0
    assert round_concentration(2.5, 0) == 3.0
    assert round_concentration(1.25, 1) == 1.3


def test_shared_edge_belongs_to_the_lower_band():
    assert sub("co", 10).category == "Moderate" and sub("co", 10).sub_index == 200
    assert sub("co", 10.1).category == "Poor"
    assert sub("co", 17).category == "Poor" and sub("co", 17).sub_index == 300


def test_missing_is_not_zero():
    result = sub("pm25", None)
    assert result.status == MISSING and result.sub_index is None
    assert sub("pm25", 0).sub_index == 0              # a real zero is different from missing


@pytest.mark.parametrize("bad", [-1, -0.001, float("nan"), float("inf"), -float("inf"),
                                 "12", True, [5]])
def test_invalid_input_gives_no_sub_index(bad):
    result = sub("pm10", bad)
    assert result.status == INVALID
    assert result.sub_index is None and result.category is None and result.reason


def test_open_ended_top_band_is_extrapolated_and_capped_at_500():
    inside = sub("pm25", 260)
    assert inside.extrapolated and inside.category == "Severe"
    assert 401 <= inside.sub_index <= 500
    assert sub("pm25", 250).extrapolated is False
    assert sub("pm25", 5000).sub_index == 500
    assert sub("co", 100).sub_index == 500


def test_result_reports_the_rounded_concentration_used():
    assert sub("pm10", 50.4).concentration == 50.0


@pytest.mark.parametrize("pollutant", ["pm25", "pm10", "no2", "co"])
def test_sub_index_never_decreases_as_concentration_rises(pollutant):
    previous = -1
    for i in range(0, 6001):                          # 0.0 .. 600.0 in steps of 0.1
        value = sub(pollutant, i / 10).sub_index
        assert 0 <= value <= 500
        assert value >= previous, f"{pollutant} dropped at {i / 10}"
        previous = value


@pytest.mark.parametrize("pollutant", ["pm25", "pm10", "no2", "co"])
def test_no_large_jump_across_a_band_boundary(pollutant):
    spec = TABLE.spec(pollutant)
    step = 10 ** -spec.precision
    for band in spec.bands[:-1]:
        lo = sub(pollutant, band.c_high).sub_index
        hi = sub(pollutant, round(band.c_high + step, 6)).sub_index
        assert 0 <= hi - lo <= 2, f"{pollutant} jumps {lo}->{hi} after {band.c_high}"