"""Read-only report on preprocessing results."""
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app                                       # noqa: E402
from database.db import db                                       # noqa: E402
from models import AirQualityReading, FilterState, ProcessedReading  # noqa: E402


def step_noise(values):
    """Average absolute change between consecutive values (smaller = smoother)."""
    diffs = [abs(b - a) for a, b in zip(values, values[1:])]
    return statistics.mean(diffs) if diffs else float("nan")


def main():
    app = create_app()
    with app.app_context():
        raw_n = AirQualityReading.query.count()
        proc_n = ProcessedReading.query.count()
        print(f"raw readings:        {raw_n}")
        print(f"processed readings:  {proc_n}")
        print(f"unprocessed:         {raw_n - proc_n}")
        print(f"filter states:       {FilterState.query.count()}")

        print("\nquality status:")
        for status, n in (db.session.query(ProcessedReading.quality_status,
                                           db.func.count()).group_by(
                ProcessedReading.quality_status).order_by(ProcessedReading.quality_status)):
            print(f"  {status:<9} {n}")

        print("\nnoise reduction (mean step change between consecutive readings):")
        print(f"  {'sensor':<10}{'param':<13}{'raw':>9}{'filtered':>10}{'reduction':>11}")
        sensors = [s for (s,) in db.session.query(ProcessedReading.sensor_id).distinct()]
        for sid in sorted(sensors):
            rows = (ProcessedReading.query.filter_by(sensor_id=sid)
                    .order_by(ProcessedReading.timestamp).all())
            for p in ("pm25", "pm10", "co", "no2", "temperature", "humidity"):
                pairs = [(getattr(r, f"raw_{p}"), getattr(r, f"filtered_{p}")) for r in rows]
                pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
                raw_noise = step_noise([a for a, _ in pairs])
                filt_noise = step_noise([b for _, b in pairs])
                red = (1 - filt_noise / raw_noise) * 100 if raw_noise else float("nan")
                print(f"  {sid:<10}{p:<13}{raw_noise:>9.3f}{filt_noise:>10.3f}{red:>10.0f}%")


if __name__ == "__main__":
    main()
    