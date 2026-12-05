"""Delete DERIVED AQI records so they can be recalculated. Raw and processed readings are never touched.

Run from the backend folder:
    python scripts/reset_aqi.py --source cpcb_historical            # shows what would be deleted
    python scripts/reset_aqi.py --source cpcb_historical --yes      # deletes, then run: python scripts/run_aqi.py --batch-size 5000
    python scripts/reset_aqi.py --sensor CPCB-ASHOK-VIHAR --yes     # one sensor only

Only rows of the table `aqi_records` are removed. They are computed data and can always be rebuilt
from `processed_readings` with run_aqi.py.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app import create_app
from database.db import db


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", help="all sensors of this source, e.g. cpcb_historical or simulated")
    group.add_argument("--sensor", help="one sensor id")
    parser.add_argument("--yes", action="store_true", help="really delete (without it nothing is changed)")
    args = parser.parse_args()

    where = "sensor_id IN (SELECT sensor_id FROM sensors WHERE source = :value)" if args.source else "sensor_id = :value"
    value = args.source or args.sensor

    app = create_app()
    with app.app_context():
        rows = db.session.execute(
            text(f"SELECT sensor_id, COUNT(*) FROM aqi_records WHERE {where} GROUP BY sensor_id ORDER BY sensor_id"),
            {"value": value}).fetchall()
        if not rows:
            print("Nothing to delete: no AQI records match.")
            return
        for sensor_id, n in rows:
            print(f"  {sensor_id:22s} {n} AQI records")
        total = sum(n for _, n in rows)
        if not args.yes:
            print(f"\nDRY RUN: {total} records would be deleted. Add --yes to delete them.")
            return
        db.session.execute(text(f"DELETE FROM aqi_records WHERE {where}"), {"value": value})
        db.session.commit()
        print(f"\nDeleted {total} AQI records. Now run: python scripts/run_aqi.py --batch-size 5000")


if __name__ == "__main__":
    main()
