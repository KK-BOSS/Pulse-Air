"""Read-only: show which database is in use and how many rows each table holds."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from database.db import db
from models import AQIRecord, ProcessedReading

app = create_app()
with app.app_context():
    print("DB:", app.config["SQLALCHEMY_DATABASE_URI"])
    print("processed_readings:", db.session.query(ProcessedReading).count())
    print("aqi_records:", db.session.query(AQIRecord).count())
    print("aqi by status:",
          db.session.query(AQIRecord.calculation_status, db.func.count())
          .group_by(AQIRecord.calculation_status).all())
    