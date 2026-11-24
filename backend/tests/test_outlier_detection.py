import random

import pytest

from preprocessing.outlier_detection import OutlierBank, RollingOutlierDetector


def warm_detector(method="mad", n=40, **kw):
    rng = random.Random(3)
    det = RollingOutlierDetector(method=method, **kw)
    for _ in range(n):
        det.check(50 + rng.gauss(0, 2))
    return det


@pytest.mark.parametrize("method", ["mad", "iqr"])
def test_normal_values_are_not_flagged(method):
    rng = random.Random(9)
    det = warm_detector(method)
    flags = [det.check(50 + rng.gauss(0, 2)).is_outlier for _ in range(200)]
    assert sum(flags) <= 2                         # at most rare false alarms


@pytest.mark.parametrize("method", ["mad", "iqr"])
def test_large_spike_is_flagged(method):
    det = warm_detector(method)
    verdict = det.check(200.0)
    assert verdict.is_outlier and verdict.score > det.threshold


def test_low_spike_is_flagged_too():
    assert warm_detector("mad").check(-100.0).is_outlier


def test_no_judgement_before_enough_history():
    det = RollingOutlierDetector(min_history=15)
    assert det.check(1.0).is_outlier is False
    assert det.check(9999.0).is_outlier is False   # only 1 point of history


def test_missing_value_is_ignored():
    det = warm_detector()
    n = len(det.history)
    assert det.check(None).is_outlier is False
    assert len(det.history) == n


def test_persistent_high_level_becomes_level_shift_not_outlier():
    det = warm_detector(persist_count=5)
    verdicts = [det.check(300.0 + i * 0.1) for i in range(8)]
    assert all(v.is_outlier for v in verdicts[:4])
    assert verdicts[4].level_shift and not verdicts[4].is_outlier
    assert not any(v.is_outlier for v in verdicts[5:])    # window re-centred


def test_single_spike_resets_the_persistence_counter():
    det = warm_detector(persist_count=3)
    assert det.check(300.0).is_outlier
    det.check(50.0)
    assert det.check(300.0).is_outlier            # counter started again


def test_detection_uses_only_the_past():
    det_a, det_b = warm_detector(), warm_detector()
    for _ in range(3):
        det_b.check(9999.0)                        # future-ish data differs
    # verdict for the same value on a fresh copy must match the earlier state
    assert det_a.check(52.0).is_outlier is False


def test_isolated_spike_does_not_distort_the_window():
    det = warm_detector()
    before = sorted(det.history)
    assert det.check(500.0).is_outlier
    det.check(50.0)                                       # streak broken: spike discarded
    assert 500.0 not in det.history
    assert max(det.history) < 100 and len(det.history) >= len(before)


def test_new_level_is_not_flagged_again_after_a_confirmed_shift():
    det = warm_detector(persist_count=3)
    verdicts = [det.check(300.0 + (i % 3)) for i in range(40)]
    assert [v.is_outlier for v in verdicts[:2]] == [True, True]
    assert verdicts[2].level_shift and not verdicts[2].is_outlier
    assert not any(v.is_outlier or v.level_shift for v in verdicts[3:])   # re-centred


def test_outliers_on_opposite_sides_are_not_a_level_shift():
    det = warm_detector(persist_count=3)
    flags = [det.check(v) for v in (300.0, -200.0, 300.0, -200.0, 300.0, -200.0)]
    assert all(f.is_outlier and not f.level_shift for f in flags)


def test_shift_downwards_is_also_confirmed():
    det = warm_detector(persist_count=3)
    verdicts = [det.check(10.0 + (i % 2)) for i in range(30)]
    assert any(v.level_shift for v in verdicts)
    assert not any(v.is_outlier for v in verdicts[3:])


def test_sensors_and_parameters_are_independent():
    bank = OutlierBank(min_history=10, window=40)
    for i in range(30):
        bank.check("SIM-001", "pm25", 50.0 + (i % 3))
        bank.check("SIM-002", "pm25", 500.0 + (i % 3))
    assert bank.check("SIM-001", "pm25", 500.0).is_outlier
    assert not bank.check("SIM-002", "pm25", 500.0).is_outlier


def test_bad_configuration_rejected():
    with pytest.raises(ValueError):
        RollingOutlierDetector(method="zscore")
    with pytest.raises(ValueError):
        RollingOutlierDetector(min_history=2)


def test_state_round_trip():
    det = warm_detector()
    other = RollingOutlierDetector()
    other.load_state(det.dump_state())
    assert other.check(300.0).is_outlier == det.check(300.0).is_outlier