import copy
import json

import pytest

from aqi.aqi_calculator import (INSUFFICIENT, INSUFFICIENT_COVERAGE, VALID,
                                PollutantReading, calculate_aqi)
from aqi.aqi_categories import all_categories, categorize
from aqi.breakpoints import DEFAULT_PATH, load_breakpoints, parse_breakpoints
from aqi.health_advisory import HEALTH_ADVISORY, get_advisory

TYPICAL = {"pm25": 45, "pm10": 120, "no2": 30, "co": 1.5}    # sub-indices 75, 114, 38, 73


# ---------- categories ----------

@pytest.mark.parametrize("aqi, name", [
    (0, "Good"), (50, "Good"), (51, "Satisfactory"), (100, "Satisfactory"),
    (101, "Moderate"), (200, "Moderate"), (201, "Poor"), (300, "Poor"),
    (301, "Very Poor"), (400, "Very Poor"), (401, "Severe"), (500, "Severe")])
def test_category_boundaries(aqi, name):
    assert categorize(aqi).name == name


@pytest.mark.parametrize("bad", [-1, 501, 1000, 50.5, "50", None, True])
def test_category_rejects_out_of_range_or_non_integer(bad):
    with pytest.raises(ValueError):
        categorize(bad)


def test_all_categories_for_the_api():
    cats = all_categories()
    assert [c["name"] for c in cats] == list(HEALTH_ADVISORY)
    assert all(c["color"] and c["advisory"] for c in cats)
    assert (cats[0]["aqi_low"], cats[-1]["aqi_high"]) == (0, 500)


def test_every_category_has_an_advisory_and_unknown_is_an_error():
    for c in load_breakpoints().categories:
        assert get_advisory(c.name)
    with pytest.raises(KeyError):
        get_advisory("Excellent")


# ---------- overall AQI ----------

def test_overall_aqi_is_the_maximum_sub_index_not_the_average():
    result = calculate_aqi(TYPICAL)
    assert result.status == VALID
    assert {k: s.sub_index for k, s in result.sub_indices.items()} == {
        "pm25": 75, "pm10": 114, "no2": 38, "co": 73}
    assert result.aqi == 114                          # max; the mean would be 75
    assert result.category == "Moderate"


def test_dominant_pollutant_is_the_one_with_the_highest_sub_index():
    assert calculate_aqi(TYPICAL).dominant_pollutant == "pm10"
    assert calculate_aqi({"pm25": 45, "pm10": 20, "no2": 30, "co": 5.0}).dominant_pollutant == "co"
    assert calculate_aqi({"pm25": 200, "pm10": 100, "no2": 30, "co": 1.5}).dominant_pollutant == "pm25"


def test_ties_are_reported_and_resolved_in_table_order():
    result = calculate_aqi({"pm25": 30, "pm10": 50, "no2": 40, "co": 0})   # 50, 50, 50, 0
    assert result.aqi == 50
    assert result.tied_pollutants == ("pm25", "pm10", "no2")
    assert result.dominant_pollutant == "pm25"


def test_missing_pollutant_is_not_treated_as_zero():
    result = calculate_aqi({"pm25": 45, "pm10": 120, "no2": 30, "co": None})
    assert result.status == VALID and result.aqi == 114
    assert "co" in result.pollutants_excluded and "co" not in result.pollutants_used
    assert result.sub_indices["co"].sub_index is None


def test_negative_concentration_is_excluded_not_zeroed():
    result = calculate_aqi({"pm25": -5, "pm10": 120, "no2": 30, "co": 1.5})
    assert "pm25" in result.pollutants_excluded
    assert result.sub_indices["pm25"].status == "invalid"
    assert result.aqi == 114


def test_a_pollutant_without_enough_hours_is_excluded():
    result = calculate_aqi({
        "pm25": PollutantReading(300, hours=10),      # needs 16 -> left out
        "pm10": PollutantReading(120, hours=20),
        "no2": PollutantReading(30, hours=20),
        "co": PollutantReading(1.5, hours=7)})
    assert result.sub_indices["pm25"].status == INSUFFICIENT_COVERAGE
    assert "10 of the 16" in result.pollutants_excluded["pm25"]
    assert result.aqi == 114                          # the unreliable 300 did not count


def test_hours_exactly_at_the_minimum_are_accepted():
    result = calculate_aqi({"pm25": PollutantReading(45, hours=16),
                            "pm10": PollutantReading(120, hours=16),
                            "no2": PollutantReading(30, hours=16)})
    assert result.status == VALID


# ---------- minimum data rules ----------

def test_two_pollutants_are_not_enough():
    result = calculate_aqi({"pm25": 45, "no2": 30})
    assert result.status == INSUFFICIENT
    assert result.aqi is None and result.category is None and result.dominant_pollutant is None
    assert any("at least 3" in r for r in result.reasons)
    assert result.sub_indices["pm25"].sub_index == 75     # sub-indices still reported


def test_nothing_measured_is_insufficient_not_zero():
    result = calculate_aqi({})
    assert result.status == INSUFFICIENT and result.aqi is None


def test_three_pollutants_with_one_particulate_is_enough():
    assert calculate_aqi({"pm25": 45, "no2": 30, "co": 1.5}).status == VALID
    assert calculate_aqi({"pm10": 120, "no2": 30, "co": 1.5}).status == VALID


def test_three_pollutants_without_pm_are_insufficient():
    raw = json.load(open(DEFAULT_PATH, encoding="utf-8"))
    raw = copy.deepcopy(raw)
    raw["pollutants"]["so2"] = copy.deepcopy(raw["pollutants"]["no2"])    # an extra pollutant
    table = parse_breakpoints(raw)
    result = calculate_aqi({"no2": 30, "co": 1.5, "so2": 30}, table)
    assert result.status == INSUFFICIENT
    assert any("PM2.5 or PM10" in r for r in result.reasons)
    assert calculate_aqi({"pm10": 120, "no2": 30, "so2": 30}, table).status == VALID


def test_adding_a_pollutant_needs_no_code_change():
    raw = copy.deepcopy(json.load(open(DEFAULT_PATH, encoding="utf-8")))
    raw["pollutants"]["so2"] = copy.deepcopy(raw["pollutants"]["no2"])
    result = calculate_aqi({"pm25": 45, "so2": 200}, parse_breakpoints(raw), min_pollutants=2)
    assert result.status == VALID and result.dominant_pollutant == "so2"
    assert "so2" not in result.cpcb_pollutants_not_measured


def test_unknown_pollutant_key_is_an_error_not_ignored():
    with pytest.raises(ValueError, match="xyz"):
        calculate_aqi({"pm25": 45, "xyz": 5})


# ---------- limitations are stated ----------

def test_four_pollutant_result_states_its_limitation():
    result = calculate_aqi(TYPICAL)
    assert result.cpcb_pollutants_not_measured == ("so2", "o3", "nh3", "pb")
    assert any("only" in n and "SO2" in n for n in result.notes)
    assert any("not yet verified" in n for n in result.notes)


def test_extrapolated_values_are_noted():
    result = calculate_aqi({"pm25": 300, "pm10": 100, "no2": 30})
    assert any("extrapolated" in n for n in result.notes)
    assert result.aqi <= 500


def test_severe_values_cap_at_500():
    result = calculate_aqi({"pm25": 5000, "pm10": 5000, "no2": 5000, "co": 500})
    assert result.aqi == 500 and result.category == "Severe"


def test_to_dict_is_json_serialisable_and_complete():
    data = calculate_aqi(TYPICAL).to_dict()
    json.dumps(data)
    assert data["aqi"] == 114 and data["category"] == "Moderate"
    assert set(data["sub_indices"]) == {"pm25", "pm10", "no2", "co"}
    assert data["sub_indices"]["pm10"]["sub_index"] == 114


def test_input_is_not_modified():
    readings = dict(TYPICAL)
    calculate_aqi(readings)
    assert readings == TYPICAL