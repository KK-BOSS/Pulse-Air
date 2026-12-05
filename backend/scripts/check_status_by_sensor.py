"""Read-only: quality status and flags of processed readings, per sensor.

Run from the backend folder:  python scripts/check_status_by_sensor.py
It never writes to the database.
"""
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app

STATUSES = ("good", "suspect", "degraded", "poor")


def main():
    uri = create_app().config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        sys.exit(f"This check is for SQLite databases (got {uri})")
    con = sqlite3.connect(f"file:{uri[len('sqlite:///'):]}?mode=ro", uri=True)

    sources = dict(con.execute("SELECT sensor_id, source FROM sensors"))
    status = defaultdict(Counter)
    flags = defaultdict(Counter)           # sensor -> flag name -> number of flagged values
    param_flags = defaultdict(lambda: defaultdict(Counter))
    flagged_rows = Counter()
    for sensor_id, quality, raw_flags in con.execute(
            "SELECT sensor_id, quality_status, quality_flags FROM processed_readings"):
        status[sensor_id][quality] += 1
        try:
            data = json.loads(raw_flags) if raw_flags else {}
        except ValueError:
            data = {}
        if isinstance(data, dict) and data:
            flagged_rows[sensor_id] += 1
            for parameter, names in data.items():
                for name in (names if isinstance(names, list) else [names]):
                    flags[sensor_id][name] += 1
                    param_flags[sensor_id][name][parameter] += 1

    print(f"{'sensor':20s} {'source':16s} {'rows':>8s}  " + "  ".join(f"{s:>9s}" for s in STATUSES))
    for sensor_id in sorted(status):
        total = sum(status[sensor_id].values())
        shares = "  ".join(f"{100 * status[sensor_id][s] / total:8.1f}%" for s in STATUSES)
        print(f"{sensor_id:20s} {sources.get(sensor_id, '?'):16s} {total:8d}  {shares}")

    print("\nFlags per sensor (number of flagged parameter values; the same row can carry several):")
    for sensor_id in sorted(flags):
        total = sum(status[sensor_id].values())
        print(f"\n  {sensor_id}  ({flagged_rows[sensor_id]} of {total} rows carry at least one flag)")
        for name, n in flags[sensor_id].most_common():
            by_param = ", ".join(f"{p}={c}" for p, c in param_flags[sensor_id][name].most_common())
            print(f"    {name:14s} {n:7d}   ({by_param})")
    con.close()


if __name__ == "__main__":
    main()
