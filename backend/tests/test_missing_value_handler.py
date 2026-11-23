import pytest

from preprocessing.missing_value_handler import PREDICT, SKIP, USE, MissingValueHandler


def test_real_value_is_used_and_zero_is_not_treated_as_missing():
    h = MissingValueHandler()
    assert h.decide("S1", "co", 0.0).action == USE


def test_short_gap_is_predicted_then_long_gap_is_skipped():
    h = MissingValueHandler(max_consecutive_predictions=3)
    actions = [h.decide("S1", "pm25", None).action for _ in range(5)]
    assert actions == [PREDICT, PREDICT, PREDICT, SKIP, SKIP]


def test_real_value_resets_the_run():
    h = MissingValueHandler(max_consecutive_predictions=2)
    h.decide("S1", "pm25", None)
    h.decide("S1", "pm25", None)
    h.decide("S1", "pm25", 10.0)
    assert h.decide("S1", "pm25", None).action == PREDICT


def test_runs_are_independent_per_sensor_and_parameter():
    h = MissingValueHandler(max_consecutive_predictions=1)
    h.decide("S1", "pm25", None)
    assert h.decide("S1", "pm25", None).action == SKIP
    assert h.decide("S2", "pm25", None).action == PREDICT
    assert h.decide("S1", "pm10", None).action == PREDICT


def test_state_round_trip():
    h = MissingValueHandler(max_consecutive_predictions=1)
    h.decide("S1", "pm25", None)
    h2 = MissingValueHandler(max_consecutive_predictions=1)
    h2.load_state(h.dump_state())
    assert h2.decide("S1", "pm25", None).action == SKIP


def test_negative_limit_rejected():
    with pytest.raises(ValueError):
        MissingValueHandler(-1)
        