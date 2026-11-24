import copy
import math
import random
from datetime import datetime, timedelta

from preprocessing.data_quality import (
    DEGRADED, GAP_RESET, GOOD, IMPUTED, MISSING, OUTLIER, POOR, RawPoint,
)
from preprocessing.processor import ReadingProcessor

T0 = datetime(2026, 1, 1, 12, 0, 0)
PARAMS = ["pm25", "pm10", "co", "no2", "temperature", "humidity"]
BASE = {"pm25": 60.0, "pm10": 110.0, "co": 1.2, "no2": 40.0, "temperature": 28.0, "humidity": 55.0}
NOISE = {"pm25": 3.0, "pm10": 5.0, "co": 0.05, "no2": 2.0, "temperature": 0.2, "humidity": 1.0}


def make_points(sensor, n=200, interval=10, seed=1, offset=0.0):
    rng = random.Random(seed)
    truth, points = [], []
    for i in range(n):
        true = {p: BASE[p] + offset + 0.0 * i for p in PARAMS}
        truth.append(true)
        vals = {p: true[p] + rng.gauss(0, NOISE[p]) for p in PARAMS}
        points.append(RawPoint(f"{sensor}-{i}", T0 + timedelta(seconds=i * interval), vals))
    return truth, points


def rmse(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


def test_filtering_reduces_error_for_every_parameter():
    truth, points = make_points("S1")
    out, _ = ReadingProcessor().process_batch("S1", points)
    for p in PARAMS:
        t = [x[p] for x in truth][20:]
        raw = [o.raw[p] for o in out][20:]
        filt = [o.filtered[p] for o in out][20:]
        assert rmse(filt, t) < rmse(raw, t), p


def test_raw_values_are_returned_unchanged():
    _, points = make_points("S1", n=30)
    snapshot = copy.deepcopy([p.values for p in points])
    out, _ = ReadingProcessor().process_batch("S1", points)
    assert [p.values for p in points] == snapshot          # input not mutated
    assert [o.raw for o in out] == snapshot                # output raw == input


def test_clean_stream_is_mostly_good():
    _, points = make_points("S1")
    out, _ = ReadingProcessor().process_batch("S1", points)
    assert sum(o.status == GOOD for o in out) / len(out) > 0.95


def test_spike_is_flagged_and_original_kept_and_filter_not_dragged():
    _, points = make_points("S1")
    points[100].values["pm25"] = 900.0
    out, _ = ReadingProcessor().process_batch("S1", points)
    assert OUTLIER in out[100].flags["pm25"]
    assert out[100].raw["pm25"] == 900.0                   # not deleted
    assert out[100].filtered["pm25"] < 200.0               # damped, not followed


def test_missing_value_is_imputed_by_prediction_not_zero():
    _, points = make_points("S1")
    points[50].values["pm25"] = None
    out, _ = ReadingProcessor().process_batch("S1", points)
    o = out[50]
    assert MISSING in o.flags["pm25"] and IMPUTED in o.flags["pm25"]
    assert o.raw["pm25"] is None
    assert abs(o.filtered["pm25"] - 60.0) < 10
    assert o.status == DEGRADED


def test_long_missing_run_leaves_filtered_value_empty():
    _, points = make_points("S1")
    for i in range(50, 60):
        points[i].values["pm25"] = None
    out, _ = ReadingProcessor(max_consecutive_predictions=3).process_batch("S1", points)
    assert out[52].filtered["pm25"] is not None            # 3rd prediction
    assert out[53].filtered["pm25"] is None                # beyond limit
    assert out[60].filtered["pm25"] is not None            # real data returns


def test_long_time_gap_resets_filter_and_is_flagged():
    _, points = make_points("S1", n=60)
    for p in points[30:]:
        p.timestamp += timedelta(seconds=3600)             # sensor offline 1 hour
    proc = ReadingProcessor()
    out, issues = proc.process_batch("S1", points)
    assert GAP_RESET in out[30].flags["pm25"]
    assert [i.kind for i in issues] == ["gap_before"]


def test_first_reading_is_not_a_gap_reset():
    _, points = make_points("S1", n=3)
    out, _ = ReadingProcessor().process_batch("S1", points)
    assert GAP_RESET not in out[0].flags["pm25"]


def test_mostly_missing_reading_is_poor():
    _, points = make_points("S1", n=40)
    for p in PARAMS[:4]:
        points[30].values[p] = None
    out, _ = ReadingProcessor().process_batch("S1", points)
    assert out[30].status == POOR


def test_unsorted_input_and_duplicate_timestamps_are_handled():
    _, points = make_points("S1", n=20)
    dup = RawPoint("S1-dup", points[5].timestamp, dict(points[5].values))
    shuffled = points[::-1] + [dup]
    out, issues = ReadingProcessor().process_batch("S1", shuffled)
    times = [o.timestamp for o in out]
    assert times == sorted(times) and len(out) == 20
    assert [i.kind for i in issues] == ["duplicate_timestamp"]


def test_sensors_do_not_share_state():
    _, a = make_points("A", seed=1, offset=0.0)
    _, b = make_points("B", seed=2, offset=100.0)
    proc = ReadingProcessor()
    out_a, _ = proc.process_batch("A", a)
    out_b, _ = proc.process_batch("B", b)
    alone, _ = ReadingProcessor().process_batch("A", a)
    assert [o.filtered for o in out_a] == [o.filtered for o in alone]
    assert abs(out_b[-1].filtered["pm25"] - 160.0) < 10


def test_no_look_ahead_future_changes_do_not_alter_past_output():
    _, points = make_points("S1", n=120)
    _, altered = make_points("S1", n=120)
    for p in altered[80:]:
        p.values["pm25"] += 400
    out1, _ = ReadingProcessor().process_batch("S1", points)
    out2, _ = ReadingProcessor().process_batch("S1", altered)
    assert [o.filtered for o in out1[:80]] == [o.filtered for o in out2[:80]]
    assert [o.flags for o in out1[:80]] == [o.flags for o in out2[:80]]


def test_state_save_and_resume_matches_one_continuous_run():
    _, points = make_points("S1", n=100)
    points[40].values["co"] = None
    full, _ = ReadingProcessor().process_batch("S1", points)

    first = ReadingProcessor()
    first.process_batch("S1", points[:50])
    resumed = ReadingProcessor()
    resumed.load_state(first.dump_state())
    rest, _ = resumed.process_batch("S1", points[50:])
    assert [o.filtered for o in rest] == [o.filtered for o in full[50:]]
    assert [o.flags for o in rest] == [o.flags for o in full[50:]]

def test_confirmed_level_shift_is_followed_quickly_and_stays_good():
    _, points = make_points("S1", n=120)
    for p in points[60:]:
        p.values["pm25"] += 100.0                          # real, lasting change
    out, _ = ReadingProcessor(outlier_kwargs={"persist_count": 3}).process_batch("S1", points)
    assert any("level_shift" in o.flags["pm25"] for o in out[60:70])
    assert abs(out[75].filtered["pm25"] - 160.0) < 8       # caught up within ~15 readings
    assert all("outlier" not in o.flags["pm25"] for o in out[70:])
    assert out[100].status == GOOD