"""Developer check for the ingestion pipeline.

Feeds many valid and invalid readings through ingest_reading() using a temporary
SQLite file, so your real pulse_air.db is not touched.
Run from the backend folder:  python scripts/check_ingestion.py
"""
import itertools
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import Flask  # noqa: E402

from config import Config  # noqa: E402
from database.db import db, init_db  # noqa: E402
from models import AirQualityReading, IngestionRejection, Sensor  # noqa: E402
from services.ingestion_service import ingest_reading  # noqa: E402
from utils.errors import APIError  # noqa: E402

NOW = datetime.now(timezone.utc)
_numbers = itertools.count(1)
tally = {"failed_checks": 0, "stored": 0, "rejected": 0}


def make(**changes) -> dict:
    """A valid reading with a unique id and timestamp, with any fields replaced."""
    n = next(_numbers)
    reading = {
        "reading_id": f"r-{n}",
        "sensor_id": "SIM-T1",
        "timestamp": (NOW - timedelta(seconds=n)).isoformat(timespec="seconds"),
        "pm25": 20.0, "pm10": 35.0, "co": 0.6, "no2": 22.0,
        "temperature": 28.0, "humidity": 55.0,
    }
    reading.update(changes)
    return reading


def without(reading: dict, *keys) -> dict:
    return {k: v for k, v in reading.items() if k not in keys}


def expect(label: str, payload, expected_code=None) -> None:
    """expected_code None means the reading should be stored."""
    try:
        ingest_reading(payload)
        outcome = None
    except APIError as exc:
        outcome = exc.code
    tally["stored" if outcome is None else "rejected"] += 1

    ok = outcome == expected_code
    if not ok:
        tally["failed_checks"] += 1
    shown = outcome or "stored"
    extra = "" if ok else f"   (expected {expected_code or 'stored'})"
    print(f"{'PASS' if ok else 'FAIL'}  {label:<44} -> {shown}{extra}")


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = Flask(__name__)
        app.config.from_object(Config)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{(Path(tmp) / 'check.db').as_posix()}"
        init_db(app)

        with app.app_context():
            db.create_all()
            db.session.add(Sensor(sensor_id="SIM-T1", location="Check sensor 1"))
            db.session.add(Sensor(
                sensor_id="SIM-T2", location="Check sensor 2",
                measurement_limits={"pm25": [0, 100], "humidity": [0, 150]},
            ))
            db.session.commit()

            first = make()
            expect("valid reading", first)
            expect("missing reading_id", without(make(), "reading_id"), "VALIDATION_ERROR")
            expect("missing timestamp", without(make(), "timestamp"), "VALIDATION_ERROR")
            expect("missing pm25", without(make(), "pm25"), "VALIDATION_ERROR")
            expect("body is not a JSON object", "hello", "INVALID_JSON")
            expect("NaN value", make(pm25=float("nan")), "VALIDATION_ERROR")
            expect("infinity value", make(co=float("inf")), "VALIDATION_ERROR")
            expect("number sent as text", make(pm10="25"), "VALIDATION_ERROR")
            expect("boolean sent as number", make(no2=True), "VALIDATION_ERROR")
            expect("absurdly large integer", make(pm25=10**400), "VALIDATION_ERROR")
            expect("timestamp is not a date", make(timestamp="yesterday"), "VALIDATION_ERROR")
            expect("timestamp without timezone",
                   make(timestamp=NOW.replace(tzinfo=None).isoformat(timespec="seconds")),
                   "VALIDATION_ERROR")
            expect("timestamp in the future",
                   make(timestamp=(NOW + timedelta(hours=1)).isoformat(timespec="seconds")),
                   "VALIDATION_ERROR")
            expect("reading_id with bad characters", make(reading_id="bad id!"), "VALIDATION_ERROR")
            expect("unknown sensor", make(sensor_id="NOPE"), "SENSOR_NOT_FOUND")
            expect("negative PM2.5", make(pm25=-1), "OUT_OF_RANGE")
            expect("humidity above 100", make(humidity=120), "OUT_OF_RANGE")
            expect("temperature 200 C", make(temperature=200), "OUT_OF_RANGE")
            expect("duplicate reading_id (resend)", first, "DUPLICATE_READING")
            expect("same sensor + timestamp, new id",
                   make(timestamp=first["timestamp"]), "DUPLICATE_TIMESTAMP")
            expect("second sensor, valid", make(sensor_id="SIM-T2"))
            expect("override: SIM-T2 PM2.5 150 (limit 100)", make(sensor_id="SIM-T2", pm25=150), "OUT_OF_RANGE")
            expect("same PM2.5 150 on SIM-T1 (default limit)", make(pm25=150))
            expect("override cannot exceed DB (humidity 120)", make(sensor_id="SIM-T2", humidity=120), "OUT_OF_RANGE")

            stored_rows = AirQualityReading.query.count()
            rejection_rows = IngestionRejection.query.count()
            counts_ok = stored_rows == tally["stored"] and rejection_rows == tally["rejected"]

            print()
            print(f"Stored readings in DB   : {stored_rows} (pipeline stored {tally['stored']})")
            print(f"Rejection rows in DB    : {rejection_rows} (pipeline rejected {tally['rejected']})")
            print(f"{'PASS' if counts_ok else 'FAIL'}  database counts match the pipeline results")
            print("Sample rejection record :", IngestionRejection.query.order_by(IngestionRejection.id).first().to_dict())

            db.session.remove()
            db.engine.dispose()

    return 0 if tally["failed_checks"] == 0 and counts_ok else 1


if __name__ == "__main__":
    sys.exit(main())