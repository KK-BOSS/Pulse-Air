"""Calculate AQI for processed readings that have none yet.

    python scripts/run_aqi.py                 # everything pending
    python scripts/run_aqi.py --sensor SIM-001
    python scripts/run_aqi.py --loop --interval 60    # keep running (Ctrl+C to stop)

Reads processed_readings and writes aqi_records only.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from services.aqi_service import count_pending, run_until_done  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Calculate CPCB AQI from processed readings.")
    parser.add_argument("--sensor", help="only this sensor ID")
    parser.add_argument("--batch-size", type=int, help="records per sensor per batch")
    parser.add_argument("--loop", action="store_true", help="repeat until stopped")
    parser.add_argument("--interval", type=int, default=60, help="seconds between loops")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        while True:
            try:
                summary = run_until_done(args.sensor, args.batch_size)
            except LookupError as exc:
                print(f"error: {exc}")
                return 1
            print(f"calculated={summary['calculated']} valid={summary['valid']} "
                  f"insufficient={summary['insufficient']} remaining={summary['remaining']}")
            for sensor_id, n in summary["sensors"].items():
                print(f"  {sensor_id}: {n}")
            for sensor_id, message in summary["errors"].items():
                print(f"  ERROR {sensor_id}: {message}")
            if not args.loop:
                return 1 if summary["errors"] else 0
            time.sleep(args.interval)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nstopped")
        sys.exit(0)