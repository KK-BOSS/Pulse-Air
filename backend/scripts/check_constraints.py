"""Developer check: confirm the database itself rejects bad data.

Uses a temporary SQLite file, so your real pulse_air.db is not touched.
Run from the backend folder:  python scripts/check_constraints.py
"""
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import Flask  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from config import Config  # noqa: E402
from database.db import db, init_db  # noqa: E402
from models import AirQualityReading, Sensor  # noqa: E402

BASE_TIME = datetime(2026, 1, 1, 12, 0, 0)


def t(n: int) -> datetime:
    """A distinct timestamp, n seconds after the base time."""
    return BASE_TIME + timedelta(seconds=n)


def make_reading(**overrides) -> AirQualityReading:
    values = dict(
        reading_id="r-ok", sensor_id="SIM-T1", timestamp=t(0),
        pm25=10.0, pm10=20.0, co=0.5, no2=15.0, temperature=25.0, humidity=50.0,
    )
    values.update(overrides)
    return AirQualityReading(**values)


def expect_rejected(label: str, row) -> bool:
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        print(f"PASS  {label} was rejected")
        return True
    db.session.rollback()
    print(f"FAIL  {label} was accepted")
    return False


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = Flask(__name__)
        app.config.from_object(Config)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{(Path(tmp) / 'check.db').as_posix()}"
        init_db(app)

        with app.app_context():
            db.create_all()
            db.session.add(Sensor(sensor_id="SIM-T1", location="Constraint check"))
            db.session.add(make_reading())
            db.session.commit()
            print("PASS  valid reading was stored")

            results = [
                expect_rejected("duplicate reading_id", make_reading(timestamp=t(1))),
                expect_rejected("same sensor and timestamp twice", make_reading(reading_id="r-2")),
                expect_rejected("negative PM2.5", make_reading(reading_id="r-3", timestamp=t(2), pm25=-1)),
                expect_rejected("humidity above 100", make_reading(reading_id="r-4", timestamp=t(3), humidity=101)),
                expect_rejected("unknown sensor", make_reading(reading_id="r-5", timestamp=t(4), sensor_id="NOPE")),
            ]
            db.session.remove()
            db.engine.dispose()

    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())