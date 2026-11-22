"""Offline check of the simulator's data generator (no server needed).

Run from the simulator folder:  python check_simulator.py
"""
import math
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import simulation_config as cfg  # noqa: E402
from sensor_simulator import SimulatedSensor  # noqa: E402

START = datetime(2026, 1, 1, 0, 0, 0)
DT = 5                          # simulated seconds per reading
DAY_STEPS = 24 * 3600 // DT     # one simulated day

failures = 0


def check(label, ok, detail=""):
    global failures
    if not ok:
        failures += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}{'' if ok else '   ' + str(detail)}")


def run(profile, seed, scenario="auto", steps=DAY_STEPS):
    sensor = SimulatedSensor(profile, random.Random(seed), scenario, 1.0, START)
    moment = START
    rows = []
    for _ in range(steps):
        values = sensor.step(moment, DT)
        rows.append((moment, sensor.regime, values))
        moment += timedelta(seconds=DT)
    return rows


def mean(values):
    values = list(values)
    return sum(values) / len(values)


def lag1_autocorrelation(xs):
    centre = mean(xs)
    numerator = sum((a - centre) * (b - centre) for a, b in zip(xs, xs[1:]))
    denominator = sum((a - centre) ** 2 for a in xs)
    return numerator / denominator


def main() -> int:
    means = {}
    for index, profile in enumerate(cfg.SENSOR_PROFILES):
        sid = profile.sensor_id
        rows = run(profile, seed=100 + index)
        values = [r[2] for r in rows]
        regimes = [r[1] for r in rows]
        pm25 = [v["pm25"] for v in values]
        means[sid] = mean(pm25)

        print(f"\n=== {sid} ({profile.location}) ===")
        shares = {name: 100 * regimes.count(name) / len(regimes) for name in cfg.REGIMES}
        print("  PM2.5 mean %.1f, max %.1f | time in conditions: %s" % (
            means[sid], max(pm25), ", ".join(f"{n} {s:.0f}%" for n, s in shares.items())))

        in_range = all(
            math.isfinite(v[f]) and lo <= v[f] <= hi
            for v in values for f, (lo, hi) in cfg.SAFE_LIMITS.items()
        )
        check("all values finite and inside the backend limits", in_range)
        check("PM10 is never below PM2.5", all(v["pm10"] >= v["pm25"] for v in values))
        check("normal, moderate and poor conditions all occur", all(r in regimes for r in cfg.REGIMES), shares)

        changes = sorted(abs(b - a) / a for a, b in zip(pm25, pm25[1:]) if a > 0)
        median_change = changes[len(changes) // 2]
        p90_change = changes[int(0.9 * (len(changes) - 1))]
        check("consecutive PM2.5 readings stay close (median change under 8%)", median_change < 0.08,
              f"{median_change:.1%}")
        check("...and 90% of changes stay under 20%", p90_change < 0.20, f"{p90_change:.1%}")
        check("PM2.5 is strongly autocorrelated (lag-1 above 0.9)", lag1_autocorrelation(pm25) > 0.9,
              f"{lag1_autocorrelation(pm25):.3f}")

        afternoon = mean(r[2]["temperature"] for r in rows if 14 <= r[0].hour < 17)
        night = mean(r[2]["temperature"] for r in rows if 2 <= r[0].hour < 5)
        check("afternoons are clearly warmer than nights", afternoon - night > 8,
              f"{afternoon:.1f} vs {night:.1f}")

        same_again = run(profile, seed=100 + index, steps=200) == run(profile, seed=100 + index, steps=200)
        different_seed = run(profile, seed=100 + index, steps=200) != run(profile, seed=999, steps=200)
        check("same seed repeats exactly, different seed differs", same_again and different_seed)

        forced = {name: mean(r[2]["pm25"] for r in run(profile, 7, scenario=name, steps=1440))
                  for name in ("normal", "poor")}
        check("forced 'poor' is much higher than forced 'normal'", forced["poor"] > 1.5 * forced["normal"], forced)

    print("\n=== comparison between sensors ===")
    garden, roadside, industrial = means["SIM-002"], means["SIM-001"], means["SIM-003"]
    check("the garden sensor is cleaner than the other two", garden < roadside and garden < industrial,
          {k: round(v, 1) for k, v in means.items()})

    print()
    print("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())