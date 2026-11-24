"""Read-only: how many distinct hours of usable data does each sensor have?"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app import create_app  # noqa: E402
from database.db import db  # noqa: E402

app = create_app()
with app.app_context():
    rows = db.session.execute(text(
        "SELECT sensor_id, "
        "COUNT(DISTINCT strftime('%Y-%m-%d %H', timestamp)) AS hours_with_data, "
        "COUNT(*) AS readings, MIN(timestamp), MAX(timestamp) "
        "FROM processed_readings WHERE quality_status != 'poor' "
        "GROUP BY sensor_id ORDER BY sensor_id"
    )).all()
    for r in rows:
        print(r)