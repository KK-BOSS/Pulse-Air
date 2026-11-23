"""Run preprocessing on unprocessed raw readings.

    python scripts/run_preprocessing.py                 # process everything once
    python scripts/run_preprocessing.py --sensor SIM-001
    python scripts/run_preprocessing.py --loop --interval 10   # keep running
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app                                      # noqa: E402
from services.preprocessing_service import run_preprocessing    # noqa: E402


def drain(sensor, batch_size):
    """Keep running batches until nothing is left (or nothing can be done)."""
    processed = late = 0
    while True:
        summary = run_preprocessing(sensor, batch_size)
        done = summary["total_processed"] + summary["total_late_arrival"]
        processed += summary["total_processed"]
        late += summary["total_late_arrival"]
        for sid, err in summary["errors"].items():
            print(f"  ERROR {sid}: {err}")
        if summary["remaining_unprocessed"] == 0 or done == 0:
            return processed, late, summary["remaining_unprocessed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sensor", help="only this sensor_id")
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--loop", action="store_true", help="repeat until Ctrl+C")
    parser.add_argument("--interval", type=float, default=10.0, help="seconds between loops")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        try:
            while True:
                processed, late, remaining = drain(args.sensor, args.batch_size)
                print(f"processed={processed} late_arrival={late} remaining={remaining}")
                if not args.loop:
                    break
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("stopped")


if __name__ == "__main__":
    main()
    