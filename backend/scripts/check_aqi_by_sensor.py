"""Read-only: AQI results per sensor (validity, value range, categories, dominant pollutant, reasons).

Run from the backend folder:  python scripts/check_aqi_by_sensor.py
It never writes to the database.
"""
import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app

CATEGORY_ORDER = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]


def main():
    uri = create_app().config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        sys.exit(f"This check is for SQLite databases (got {uri})")
    con = sqlite3.connect(f"file:{uri[len('sqlite:///'):]}?mode=ro", uri=True)
    sources = dict(con.execute("SELECT sensor_id, source FROM sensors"))

    total = Counter()
    valid_values = defaultdict(list)
    categories = defaultdict(Counter)
    dominant = defaultdict(Counter)
    reasons = defaultdict(Counter)
    first_valid, last_valid = {}, {}
    for sensor_id, ts, aqi, category, dom, status, details in con.execute(
            "SELECT sensor_id, timestamp, overall_aqi, aqi_category, dominant_pollutant, "
            "calculation_status, details FROM aqi_records ORDER BY timestamp"):
        total[sensor_id] += 1
        if status == "valid":
            valid_values[sensor_id].append(aqi)
            categories[sensor_id][category] += 1
            dominant[sensor_id][dom] += 1
            first_valid.setdefault(sensor_id, ts)
            last_valid[sensor_id] = ts
        else:
            try:
                for reason in (json.loads(details or "{}").get("reasons") or [])[:1]:
                    reasons[sensor_id][reason[:90]] += 1
            except ValueError:
                pass

    print(f"{'sensor':20s} {'source':16s} {'records':>8s} {'valid':>8s} {'valid%':>7s}   AQI min / median / p95 / max")
    for sensor_id in sorted(total):
        values = sorted(valid_values[sensor_id])
        n = len(values)
        spread = (f"{values[0]} / {int(statistics.median(values))} / {values[int(0.95 * (n - 1))]} / {values[-1]}"
                  if n else "no valid AQI yet")
        print(f"{sensor_id:20s} {sources.get(sensor_id, '?'):16s} {total[sensor_id]:8d} {n:8d} "
              f"{100 * n / total[sensor_id]:6.1f}%   {spread}")

    for sensor_id in sorted(total):
        if not valid_values[sensor_id]:
            continue
        n = len(valid_values[sensor_id])
        print(f"\n{sensor_id}: valid from {first_valid[sensor_id]} to {last_valid[sensor_id]}")
        print("  categories: " + ", ".join(
            f"{c} {100 * categories[sensor_id][c] / n:.0f}%" for c in CATEGORY_ORDER if categories[sensor_id][c]))
        print("  dominant pollutant: " + ", ".join(
            f"{p} {100 * k / n:.0f}%" for p, k in dominant[sensor_id].most_common()))

    print("\nMost common reason an AQI could not be calculated:")
    for sensor_id in sorted(total):
        if reasons[sensor_id]:
            reason, k = reasons[sensor_id].most_common(1)[0]
            print(f"  {sensor_id:20s} {k:7d} x  {reason}")
    con.close()


if __name__ == "__main__":
    main()
