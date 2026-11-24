import math
import random
from datetime import datetime, timedelta

import pytest

from preprocessing.kalman_filter import KalmanBank, ScalarKalmanFilter

T0 = datetime(2026, 1, 1, 12, 0, 0)


def t(seconds):
    return T0 + timedelta(seconds=seconds)


def noisy_series(n=400, dt=10, noise_sd=3.0, seed=7):
    rng = random.Random(seed)
    truth, readings, x = [], [], 50.0
    for i in range(n):
        x += rng.gauss(0, 0.2)                 # slow drift
        truth.append(x)
        readings.append(x + rng.gauss(0, noise_sd))
    return truth, readings


def rmse(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


def test_first_reading_initialises_filter():
    f = ScalarKalmanFilter(q_per_second=0.05, r=9.0)
    res = f.step(t(0), 42.0)
    assert res.estimate == 42.0 and res.reset and res.updated


def test_filter_reduces_noise_compared_with_raw():
    truth, raw = noisy_series()
    f = ScalarKalmanFilter(q_per_second=0.004, r=9.0)
    filtered = [f.step(t(i * 10), z).estimate for i, z in enumerate(raw)]
    assert rmse(filtered[20:], truth[20:]) < 0.7 * rmse(raw[20:], truth[20:])


def test_gain_is_between_zero_and_one_and_settles():
    _, raw = noisy_series(n=200)
    f = ScalarKalmanFilter(q_per_second=0.004, r=9.0)
    gains = []
    for i, z in enumerate(raw):
        res = f.step(t(i * 10), z)
        if res.gain is not None:
            gains.append(res.gain)
    assert all(0 < g < 1 for g in gains)
    assert abs(gains[-1] - gains[-2]) < 1e-3          # steady state reached


def test_variance_shrinks_after_update_and_grows_when_predicting():
    f = ScalarKalmanFilter(q_per_second=0.05, r=9.0)
    f.step(t(0), 50.0)
    f.step(t(10), 51.0)
    p_after_update = f.p
    res = f.step(t(20), None)
    assert res.predicted_only and not res.updated
    assert f.p > p_after_update
    assert res.estimate == pytest.approx(f.x)


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf")])
def test_invalid_measurements_only_predict(bad):
    f = ScalarKalmanFilter(0.05, 9.0)
    f.step(t(0), 50.0)
    res = f.step(t(10), bad)
    assert res.predicted_only and res.estimate == pytest.approx(50.0)


def test_no_estimate_before_first_valid_measurement():
    f = ScalarKalmanFilter(0.05, 9.0)
    res = f.step(t(0), None)
    assert res.estimate is None


def test_long_gap_resets_filter():
    f = ScalarKalmanFilter(0.05, 9.0, max_gap_seconds=300)
    f.step(t(0), 50.0)
    res = f.step(t(1000), 200.0)                      # sensor was offline
    assert res.reset and res.estimate == 200.0        # no dragging towards 50


def test_long_gap_with_missing_value_clears_state():
    f = ScalarKalmanFilter(0.05, 9.0, max_gap_seconds=300)
    f.step(t(0), 50.0)
    res = f.step(t(1000), None)
    assert res.estimate is None and f.x is None


def test_out_of_order_or_duplicate_time_is_rejected():
    f = ScalarKalmanFilter(0.05, 9.0)
    f.step(t(10), 50.0)
    with pytest.raises(ValueError):
        f.step(t(10), 51.0)
    with pytest.raises(ValueError):
        f.step(t(5), 51.0)


def test_no_look_ahead_future_data_does_not_change_past_output():
    _, raw = noisy_series(n=100)
    altered = raw[:60] + [v + 500 for v in raw[60:]]
    f1 = ScalarKalmanFilter(0.004, 9.0)
    f2 = ScalarKalmanFilter(0.004, 9.0)
    out1 = [f1.step(t(i * 10), z).estimate for i, z in enumerate(raw)]
    out2 = [f2.step(t(i * 10), z).estimate for i, z in enumerate(altered)]
    assert out1[:60] == out2[:60]


def test_larger_r_scale_reduces_influence_of_a_suspect_reading():
    a = ScalarKalmanFilter(0.004, 9.0)
    b = ScalarKalmanFilter(0.004, 9.0)
    for f in (a, b):
        for i in range(20):
            f.step(t(i * 10), 50.0)
    normal = a.step(t(200), 150.0).estimate
    damped = b.step(t(200), 150.0, r_scale=25.0).estimate
    assert 50.0 < damped < normal < 150.0


def test_invalid_configuration_is_rejected():
    with pytest.raises(ValueError):
        ScalarKalmanFilter(0.05, 0.0)
    with pytest.raises(ValueError):
        ScalarKalmanFilter(-1, 9.0)


def test_sensors_and_parameters_have_independent_state():
    bank = KalmanBank()
    bank.step("SIM-001", "pm25", t(0), 100.0)
    bank.step("SIM-002", "pm25", t(0), 10.0)
    bank.step("SIM-001", "pm10", t(0), 200.0)
    bank.step("SIM-001", "pm25", t(10), 104.0)
    assert bank.get("SIM-002", "pm25").x == 10.0
    assert bank.get("SIM-001", "pm10").x == 200.0
    assert bank.get("SIM-001", "pm25").x != bank.get("SIM-002", "pm25").x


def test_unknown_parameter_raises():
    with pytest.raises(KeyError):
        KalmanBank().step("SIM-001", "ozone", t(0), 1.0)


def test_state_dump_and_load_continues_identically():
    _, raw = noisy_series(n=60)
    full = ScalarKalmanFilter(0.004, 9.0)
    expected = [full.step(t(i * 10), z).estimate for i, z in enumerate(raw)]

    first = ScalarKalmanFilter(0.004, 9.0)
    for i, z in enumerate(raw[:30]):
        first.step(t(i * 10), z)
    resumed = ScalarKalmanFilter(0.004, 9.0)
    resumed.load_state(first.dump_state())
    got = [resumed.step(t(i * 10), z).estimate for i, z in enumerate(raw[30:], start=30)]
    assert got == expected[30:]


def test_inflate_makes_the_filter_follow_the_next_measurement():
    a = ScalarKalmanFilter(0.004, 9.0)
    b = ScalarKalmanFilter(0.004, 9.0)
    for f in (a, b):
        for i in range(30):
            f.step(t(i * 10), 50.0)
    b.inflate(90.0)
    slow = a.step(t(300), 150.0).estimate
    fast = b.step(t(300), 150.0).estimate
    assert 50.0 < slow < fast < 150.0 and fast > 130.0


def test_inflate_never_lowers_uncertainty_and_ignores_empty_filter():
    f = ScalarKalmanFilter(0.004, 9.0)
    f.inflate(100.0)                                      # no state yet: nothing happens
    assert f.p is None
    f.step(t(0), 10.0)
    p = f.p
    f.inflate(p / 2)
    assert f.p == p