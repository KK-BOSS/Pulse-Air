"""Read-only database health report: migration version, sensors, nullability, foreign keys.

Run from the backend folder:  python scripts/check_db_integrity.py
It never writes to the database.
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


def sqlite_path(uri):
    if not uri.startswith("sqlite:///"):
        sys.exit(f"This check is for SQLite databases (got {uri})")
    return uri[len("sqlite:///"):]


def main():
    app = create_app()
    path = sqlite_path(app.config["SQLALCHEMY_DATABASE_URI"])
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    q = lambda sql: con.execute(sql).fetchall()
    tables = {r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table'")}

    print("Database:", path)
    if "alembic_version" in tables:
        print("Migration version:", q("SELECT version_num FROM alembic_version")[0][0])
    print("\nTable row counts:")
    for t in ("sensors", "air_quality_readings", "processed_readings", "filter_states", "aqi_records", "ingestion_rejections"):
        if t in tables:
            print(f"  {t:22s} {q(f'SELECT COUNT(*) FROM {t}')[0][0]}")

    print("\nSensors by source:")
    for sensor_id, source, n in q(
        "SELECT s.sensor_id, s.source, COUNT(r.id) FROM sensors s "
        "LEFT JOIN air_quality_readings r ON r.sensor_id = s.sensor_id GROUP BY s.sensor_id ORDER BY s.sensor_id"
    ):
        print(f"  {sensor_id:22s} {source:16s} {n} raw readings")

    cols = {r[1]: r[3] for r in q("PRAGMA table_info(air_quality_readings)")}   # name -> notnull flag
    values = ("pm25", "pm10", "co", "no2", "temperature", "humidity")
    print("\nValue columns allow NULL:", all(cols[c] == 0 for c in values))
    print("Key columns still NOT NULL:", all(cols[c] == 1 for c in ("reading_id", "sensor_id", "timestamp")))

    for table in ("air_quality_readings", "processed_readings", "aqi_records"):
        if table in tables:
            refs = [f"{r[2]}({r[3]})" for r in q(f"PRAGMA foreign_key_list({table})")]
            print(f"Foreign keys of {table}: {', '.join(refs)}")
    broken = q("PRAGMA foreign_key_check")
    print("\nForeign key violations:", len(broken))
    ddl = q("SELECT sql FROM sqlite_master WHERE name='air_quality_readings'")[0][0]
    for name in ("pm25_non_negative", "humidity_percent"):
        print(f"Constraint ck_air_quality_readings_{name} present:", f"ck_air_quality_readings_{name}" in ddl)
    con.close()


if __name__ == "__main__":
    main()
