"""Statistical check: does the Delhi model behave like the real CPCB stations?

Offline (no backend needed). Simulates a month of 1-minute readings per sensor, aggregates to
hourly means and compares with delhi_profile.json:  monthly median PM2.5, hourly log-change
spread, PM10/PM2.5 ratio, hour-to-hour autocorrelation of PM2.5.   Usage:
    python check_delhi_model.py [--profile-file delhi_profile.json] [--seed 1]
"""
import argparse
import json
import math
import random
import statistics as stats
from datetime import datetime, timedelta

import delhi_model as dm
import simulation_config as cfg

MONTHS = (1, 4, 7, 10)
DAYS, STEP = 30, 60.0


def run(delhi, profile, month, seed):
    sensor = dm.DelhiSensor(profile, random.Random(seed), delhi, "auto", None, month)
    t = datetime(2026, month, 1)
    hours = {}
    for _ in range(int(DAYS * 86400 / STEP)):
        v = sensor.step(t, STEP)
        hours.setdefault(t.replace(minute=0, second=0), []).append(v)
        t += timedelta(seconds=STEP)
    keys = sorted(hours)
    series = {p: [sum(r[p] for r in hours[k]) / len(hours[k]) for k in keys] for p in dm.PARAMS}
    return series


def autocorr(x):
    m = sum(x) / len(x)
    num = sum((a - m) * (b - m) for a, b in zip(x, x[1:]))
    return num / sum((a - m) ** 2 for a in x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile-file", default=None)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    delhi = dm.DelhiProfile.load(args.profile_file)
    print("SIMULATED values vs. real-station profile (monthly medians of hourly PM2.5, ug/m3)\n")
    print(f"{'sensor':8}{'station':8}{'month':>6}{'sim median':>12}{'real mean-of-hours':>20}{'PM10/PM2.5':>12}{'log-chg std':>13}{'autocorr':>10}")
    for profile in cfg.SENSOR_PROFILES:
        st = delhi.station(profile.station)
        for month in MONTHS:
            s = run(delhi, profile, month, args.seed + month)
            real = math.exp(sum(st._cell("pm25", month, h) for h in range(24)) / 24)
            pm25 = s["pm25"]
            ratio = stats.median(a / b for a, b in zip(s["pm10"], pm25))
            dlog = [math.log(b / a) for a, b in zip(pm25, pm25[1:])]
            print(f"{profile.sensor_id:8}{profile.station:8}{month:>6}{stats.median(pm25):>12.1f}{real:>20.1f}"
                  f"{ratio:>12.2f}{stats.pstdev(dlog):>13.2f}{autocorr(pm25):>10.2f}")
    print("\nTargets from the real stations: hourly log-change std 0.27-0.33, PM10/PM2.5 about 2.2-2.5.")
    print("The 'real' column is the geometric mean of the 24 hourly typical values for that month.")


if __name__ == "__main__":
    main()
