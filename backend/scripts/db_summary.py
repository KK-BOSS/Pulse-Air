"""Developer utility: read-only summary of what is stored in pulse_air.db.

Run from the backend folder:  python scripts/db_summary.py
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import Config  # noqa: E402


def main() -> None:
    prefix = "sqlite:///"
    uri = Config.SQLALCHEMY_DATABASE_URI
    if not uri.startswith(prefix):
        sys.exit("This utility only supports SQLite databases.")
    path = Path(uri[len(prefix):])
    if not path.exists():
        sys.exit(f"Database file not found: {path}")

    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)   # read-only

    print(f"Database: {path}\n")
    print("Readings per sensor:")
    print(f"  {'sensor':<10} {'readings':>8}  {'first reading (UTC)':<27} last reading (UTC)")
    for sensor_id, count, first, last in conn.execute(
        "SELECT s.sensor_id, COUNT(r.id), MIN(r.timestamp), MAX(r.timestamp) "
        "FROM sensors s LEFT JOIN air_quality_readings r ON r.sensor_id = s.sensor_id "
        "GROUP BY s.sensor_id ORDER BY s.sensor_id"
    ):
        print(f"  {sensor_id:<10} {count:>8}  {str(first):<27} {last}")

    total = conn.execute("SELECT COUNT(*) FROM air_quality_readings").fetchone()[0]
    rejected = conn.execute("SELECT COUNT(*) FROM ingestion_rejections").fetchone()[0]
    print(f"\nTotal readings stored: {total}")
    print(f"Total rejections logged: {rejected}")
    for code, count in conn.execute(
        "SELECT error_code, COUNT(*) FROM ingestion_rejections GROUP BY error_code ORDER BY 2 DESC"
    ):
        print(f"    {code}: {count}")

    print("\nLatest 5 readings:")
    print(f"  {'timestamp':<27} {'sensor':<8} {'pm25':>6} {'pm10':>6} {'co':>5} {'no2':>6} {'temp':>5} {'hum':>5}")
    for ts, sid, pm25, pm10, co, no2, temp, hum in conn.execute(
        "SELECT timestamp, sensor_id, pm25, pm10, co, no2, temperature, humidity "
        "FROM air_quality_readings ORDER BY timestamp DESC, id DESC LIMIT 5"
    ):
        print(f"  {str(ts):<27} {sid:<8} {pm25:>6} {pm10:>6} {co:>5} {no2:>6} {temp:>5} {hum:>5}")

    conn.close()


if __name__ == "__main__":
    main()