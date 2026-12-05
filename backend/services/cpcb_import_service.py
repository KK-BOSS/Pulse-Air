"""Import archived CPCB station files as raw readings.

The CSV files are only ever READ. Each hourly row becomes one row in
`air_quality_readings` for an archive sensor (`sensors.source = 'cpcb_historical'`),
so the existing Kalman / AQI pipeline can process it exactly like any other sensor.

Rules:
- Raw values are stored as measured. A missing value is stored as NULL, never as 0.
- File timestamps are India Standard Time (UTC+05:30); the database stores naive UTC.
- A value the database cannot hold (negative, or humidity above 100) is stored as NULL
  and counted in the report; it is never "fixed" to a made-up number.
- A row where all six parameters are missing carries no information and is skipped.
- The import is repeatable: a reading that is already stored is skipped, never rewritten.
"""
import re
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import pandas as pd

from database.db import db, utc_now
from models import AirQualityReading, Sensor
from models.sensor import SOURCE_CPCB_HISTORICAL

IST_OFFSET = timedelta(hours=5, minutes=30)
CHUNK_SIZE = 5000

# CPCB site id -> (sensor_id used in Pulse Air, location text)
STATIONS = {
    301: ("CPCB-ANAND-VIHAR", "CPCB archive - Anand Vihar, Delhi (DPCC)"),
    1420: ("CPCB-ASHOK-VIHAR", "CPCB archive - Ashok Vihar, Delhi (DPCC)"),
    5393: ("CPCB-CHANDNI-CHOWK", "CPCB archive - Chandni Chowk, Delhi (IITM)"),
}

# CSV column -> database column
COLUMNS = {
    "PM2.5 (µg/m³)": "pm25",
    "PM10 (µg/m³)": "pm10",
    "CO (mg/m³)": "co",
    "NO2 (µg/m³)": "no2",
    "AT (°C)": "temperature",
    "RH (%)": "humidity",
}
FILE_RE = re.compile(r"Raw_Data_(\d{4})_site_(\d+)_")


class ImportError_(Exception):
    """Raised when an import cannot be done safely."""


@dataclass
class ImportReport:
    sensor_id: str
    site: int
    files: int = 0
    rows_read: int = 0
    duplicate_timestamps: int = 0
    skipped_all_missing: int = 0
    skipped_existing: int = 0
    inserted: int = 0
    nulls: dict = field(default_factory=lambda: {c: 0 for c in COLUMNS.values()})
    invalid_to_null: dict = field(default_factory=dict)
    first_utc: str = None
    last_utc: str = None

    def to_dict(self):
        return self.__dict__.copy()


def find_files(folder, sites=None):
    """One file per (site, year). If a copy exists twice, the newest copy wins."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ImportError_(f"Folder not found: {folder}")
    wanted = set(sites or STATIONS)
    chosen = {}
    for path in folder.glob("*Raw_Data_*_site_*_1Hr.csv"):
        match = FILE_RE.search(path.name)
        if not match or int(match.group(2)) not in wanted:
            continue
        key = (int(match.group(2)), int(match.group(1)))
        if key not in chosen or path.stat().st_mtime > chosen[key].stat().st_mtime:
            chosen[key] = path
    return chosen


def _read_station(files, site, report):
    frames = []
    for (s, _year), path in sorted(files.items()):
        if s != site:
            continue
        frame = pd.read_csv(
            path, na_values=["NA", "", "None"], low_memory=False,
            usecols=lambda c: c == "Timestamp" or c in COLUMNS,
        )
        frames.append(frame)
        report.files += 1
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    report.rows_read = len(df)
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
    df = df.dropna(subset=["Timestamp"])
    before = len(df)
    df = df.drop_duplicates("Timestamp", keep="first").sort_values("Timestamp")
    report.duplicate_timestamps = before - len(df)
    df = df.rename(columns=COLUMNS)
    for column in COLUMNS.values():
        df[column] = pd.to_numeric(df[column], errors="coerce") if column in df else float("nan")
    df["timestamp_utc"] = df["Timestamp"] - IST_OFFSET
    return df


def _clean_value(column, value, report):
    """Return a float or None. Values the database would reject become None (and are counted)."""
    if pd.isna(value):
        report.nulls[column] += 1
        return None
    value = float(value)
    invalid = value < 0 or (column == "humidity" and value > 100)
    if invalid:
        report.invalid_to_null[column] = report.invalid_to_null.get(column, 0) + 1
        report.nulls[column] += 1
        return None
    return value


def ensure_sensor(sensor_id, location):
    sensor = Sensor.query.filter_by(sensor_id=sensor_id).first()
    if sensor is None:
        sensor = Sensor(sensor_id=sensor_id, location=location, source=SOURCE_CPCB_HISTORICAL)
        db.session.add(sensor)
        db.session.flush()
    elif sensor.source != SOURCE_CPCB_HISTORICAL:
        raise ImportError_(
            f"Sensor '{sensor_id}' already exists with source '{sensor.source}'. "
            "Refusing to mix archive data into it."
        )
    return sensor


def import_station(files, site, dry_run=False):
    """Import one station. Everything for the station is committed together, or not at all."""
    if site not in STATIONS:
        raise ImportError_(f"Unknown site {site}. Known sites: {sorted(STATIONS)}")
    sensor_id, location = STATIONS[site]
    report = ImportReport(sensor_id=sensor_id, site=site)
    df = _read_station(files, site, report)
    if df is None:
        raise ImportError_(f"No files found for site {site}.")

    try:
        ensure_sensor(sensor_id, location)
        existing = {r[0] for r in db.session.query(AirQualityReading.reading_id)
                    .filter(AirQualityReading.sensor_id == sensor_id)}
        received_at = utc_now()
        batch = []
        for row in df.itertuples(index=False):
            ts = row.timestamp_utc.to_pydatetime()
            values = {c: _clean_value(c, getattr(row, c), report) for c in COLUMNS.values()}
            if all(v is None for v in values.values()):
                report.skipped_all_missing += 1
                continue
            reading_id = f"{sensor_id}-{ts:%Y%m%d%H%M}"
            if reading_id in existing:
                report.skipped_existing += 1
                continue
            batch.append({"reading_id": reading_id, "sensor_id": sensor_id, "timestamp": ts,
                          "received_at": received_at, **values})
            report.inserted += 1
            report.first_utc = report.first_utc or ts.isoformat() + "Z"
            report.last_utc = ts.isoformat() + "Z"
            if len(batch) >= CHUNK_SIZE:
                db.session.bulk_insert_mappings(AirQualityReading, batch)
                batch = []
        if batch:
            db.session.bulk_insert_mappings(AirQualityReading, batch)
        if dry_run:
            db.session.rollback()
        else:
            db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return report
