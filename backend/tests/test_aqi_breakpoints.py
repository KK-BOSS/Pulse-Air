import copy
import json

import pytest

from aqi.breakpoints import (DEFAULT_PATH, BreakpointError, load_breakpoints,
                             parse_breakpoints)


@pytest.fixture
def raw():
    with open(DEFAULT_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def test_table_loads_with_six_categories_in_order():
    table = load_breakpoints()
    assert [c.name for c in table.categories] == [
        "Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
    assert [(c.aqi_low, c.aqi_high) for c in table.categories] == [
        (0, 50), (51, 100), (101, 200), (201, 300), (301, 400), (401, 500)]


def test_the_four_sensor_pollutants_are_configured():
    table = load_breakpoints()
    assert set(table.pollutants) == {"pm25", "pm10", "no2", "co"}


def test_averaging_windows_and_minimum_hours():
    t = load_breakpoints()
    assert (t.spec("pm25").averaging_hours, t.spec("pm25").min_hours) == (24, 16)
    assert (t.spec("pm10").averaging_hours, t.spec("no2").averaging_hours) == (24, 24)
    assert (t.spec("co").averaging_hours, t.spec("co").min_hours) == (8, 6)


@pytest.mark.parametrize("key, expected", [
    ("pm25", [(0, 30), (31, 60), (61, 90), (91, 120), (121, 250), (250, None)]),
    ("pm10", [(0, 50), (51, 100), (101, 250), (251, 350), (351, 430), (430, None)]),
    ("no2", [(0, 40), (41, 80), (81, 180), (181, 280), (281, 400), (400, None)]),
    ("co", [(0, 1.0), (1.1, 2.0), (2.1, 10), (10, 17), (17, 34), (34, None)]),
])
def test_breakpoints_match_the_cpcb_table(key, expected):
    bands = load_breakpoints().spec(key).bands
    assert [(b.c_low, b.c_high) for b in bands] == expected


def test_every_band_is_tied_to_its_category_index_range():
    for spec in load_breakpoints().pollutants.values():
        assert [(b.i_low, b.i_high) for b in spec.bands] == [
            (0, 50), (51, 100), (101, 200), (201, 300), (301, 400), (401, 500)]


def test_only_the_last_band_is_open_ended():
    for spec in load_breakpoints().pollutants.values():
        assert all(b.c_high is not None for b in spec.bands[:-1])
        assert spec.bands[-1].c_high is None


def test_table_is_marked_unverified_until_checked_against_the_official_report():
    table = load_breakpoints()
    assert table.verified is False
    assert "Verify" in table.source["note"]


def test_unknown_pollutant_is_a_clear_error():
    with pytest.raises(KeyError, match="so2"):
        load_breakpoints().spec("so2")


def test_loader_result_is_cached():
    assert load_breakpoints() is load_breakpoints()


def test_gap_larger_than_one_step_is_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["pollutants"]["pm25"]["bands"][1][0] = 35          # 30 -> 35 leaves a hole
    with pytest.raises(BreakpointError, match="previous band ends"):
        parse_breakpoints(bad)


def test_overlapping_bands_are_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["pollutants"]["pm10"]["bands"][2][0] = 90          # starts inside previous band
    with pytest.raises(BreakpointError):
        parse_breakpoints(bad)


def test_missing_band_is_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["pollutants"]["no2"]["bands"].pop()
    with pytest.raises(BreakpointError, match="one band per category"):
        parse_breakpoints(bad)


def test_open_ended_band_in_the_middle_is_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["pollutants"]["co"]["bands"][2][1] = None
    with pytest.raises(BreakpointError, match="open-ended"):
        parse_breakpoints(bad)


def test_non_contiguous_categories_are_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["categories"][1]["aqi_low"] = 55
    with pytest.raises(BreakpointError, match="contiguous"):
        parse_breakpoints(bad)


def test_missing_field_is_rejected(raw):
    bad = copy.deepcopy(raw)
    del bad["pollutants"]["co"]["unit"]
    with pytest.raises(BreakpointError, match="unit"):
        parse_breakpoints(bad)


def test_minimum_hours_cannot_exceed_the_window(raw):
    bad = copy.deepcopy(raw)
    bad["pollutants"]["co"]["min_hours"] = 9
    with pytest.raises(BreakpointError, match="min_hours"):
        parse_breakpoints(bad)