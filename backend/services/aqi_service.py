"""Calculate and store AQI records from processed (filtered) readings.

Separate from ingestion and preprocessing: it only READS processed_readings
and WRITES aqi_records. Each sensor is calculated in its own transaction, so a
failure for one sensor leaves the others (and all earlier records) untouched.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Dict, Optional

from flask import current_app

from aqi.aqi_calculator import AQIResult, calculate_aqi
from aqi.breakpoints import load_breakpoints
from aqi.windowing import RollingHourlyAverager
from database.db import db
from models import AQIRecord, ProcessedReading, Sensor

# rows/values left out of the averages (they are estimates, not measurements)
EXCLUDED_STATUSES = frozenset({"poor"})
EXCLUDED_FLAGS = frozenset({"imputed", "missing", "invalid", "saturated"})


def _setting(name: str, default):
    return current_app.config.get(name, default)


def _min_readings_for(sensor_id: str) -> int:
    """Readings needed in a clock hour for that hour to count.

    Simulated sensors send many readings per hour (default 6). Archive stations send exactly
    one hourly average, so their source is listed in AQI_MIN_READINGS_PER_HOUR_BY_SOURCE.
    """
    sensor = Sensor.query.filter_by(sensor_id=sensor_id).first()
    by_source = _setting("AQI_MIN_READINGS_PER_HOUR_BY_SOURCE", {})
    default = _setting("AQI_MIN_READINGS_PER_HOUR", 6)
    return by_source.get(sensor.source, default) if sensor else default


def _pending_query(sensor_id: Optional[str] = None):
    query = (
        db.session.query(ProcessedReading)
        .outerjoin(AQIRecord, AQIRecord.processed_reading_id == ProcessedReading.id)
        .filter(AQIRecord.id.is_(None))
    )
    if sensor_id:
        query = query.filter(ProcessedReading.sensor_id == sensor_id)
    return query


def count_pending(sensor_id: Optional[str] = None) -> int:
    return _pending_query(sensor_id).count()


def _usable_values(row: ProcessedReading, pollutants) -> dict:
    """Filtered values that may go into an average (never raw, never imputed)."""
    if row.quality_status in EXCLUDED_STATUSES:
        return {}
    flags = row.quality_flags if isinstance(row.quality_flags, dict) else {}
    values = {}
    for key in pollutants:
        value = getattr(row, f"filtered_{key}", None)
        if value is None or EXCLUDED_FLAGS & set(flags.get(key) or ()):
            continue
        values[key] = value
    return values


def _build_record(row: ProcessedReading, result: AQIResult, windows: dict, table) -> AQIRecord:
    details = {
        "windows": {
            key: {"average": None if r.concentration is None else round(r.concentration, 4),
                  "hours": r.hours,
                  "window_hours": table.pollutants[key].averaging_hours,
                  "min_hours": table.pollutants[key].min_hours}
            for key, r in windows.items()},
        "pollutant_status": {k: s.status for k, s in result.sub_indices.items()},
        "excluded": dict(result.pollutants_excluded),
        "not_measured": list(result.cpcb_pollutants_not_measured),
        "reasons": list(result.reasons),
        "notes": list(result.notes),
        "tied_pollutants": list(result.tied_pollutants),
        "table_verified": table.verified,
    }
    return AQIRecord(
        processed_reading_id=row.id,
        sensor_id=row.sensor_id,
        timestamp=row.timestamp,
        **{f"{key}_sub_index": s.sub_index for key, s in result.sub_indices.items()},
        overall_aqi=result.aqi,
        aqi_category=result.category,
        dominant_pollutant=result.dominant_pollutant,
        calculation_status=result.status,
        pollutants_available=list(result.pollutants_used),
        details=details,
    )


def _calculate_sensor(sensor_id: str, limit: int, min_readings: int) -> Dict[str, int]:
    table = load_breakpoints()
    pending = (_pending_query(sensor_id)
               .order_by(ProcessedReading.timestamp, ProcessedReading.id).limit(limit).all())
    if not pending:
        return {"calculated": 0, "valid": 0, "insufficient": 0}
    pending_ids = {row.id for row in pending}
    longest = max(s.averaging_hours for s in table.pollutants.values())
    rows = (db.session.query(ProcessedReading)
            .filter(ProcessedReading.sensor_id == sensor_id,
                    ProcessedReading.timestamp >= pending[0].timestamp - timedelta(hours=longest),
                    ProcessedReading.timestamp <= pending[-1].timestamp)
            .order_by(ProcessedReading.timestamp, ProcessedReading.id).all())

    averager = RollingHourlyAverager(table, min_readings)
    valid = insufficient = 0
    for row in rows:                                   # oldest first: past data only
        averager.add(row.timestamp, _usable_values(row, table.pollutants))
        if row.id not in pending_ids:
            continue
        windows = averager.snapshot(row.timestamp)
        result = calculate_aqi(windows, table)
        db.session.add(_build_record(row, result, windows, table))
        valid += result.is_valid
        insufficient += not result.is_valid
    db.session.commit()
    return {"calculated": valid + insufficient, "valid": valid, "insufficient": insufficient}


def run_aqi_calculation(sensor_id: Optional[str] = None, batch_size: Optional[int] = None) -> dict:
    """Calculate AQI for pending processed readings (up to batch_size per sensor)."""
    if sensor_id and not Sensor.query.filter_by(sensor_id=sensor_id).first():
        raise LookupError(f"Sensor {sensor_id} not found")
    limit = batch_size or _setting("AQI_BATCH_SIZE", 2000)

    sensor_ids = [r[0] for r in _pending_query(sensor_id)
                  .with_entities(ProcessedReading.sensor_id).distinct().order_by(ProcessedReading.sensor_id)]
    totals = {"calculated": 0, "valid": 0, "insufficient": 0}
    per_sensor: Dict[str, int] = {}
    errors: Dict[str, str] = {}
    for sid in sensor_ids:
        try:
            counts = _calculate_sensor(sid, limit, _min_readings_for(sid))
        except Exception as exc:                       # keep going; this sensor is rolled back
            db.session.rollback()
            errors[sid] = str(exc)
            continue
        per_sensor[sid] = counts["calculated"]
        for key in totals:
            totals[key] += counts[key]
    return {**totals, "remaining": count_pending(sensor_id), "sensors": per_sensor, "errors": errors}


def run_until_done(sensor_id: Optional[str] = None, batch_size: Optional[int] = None,
                   max_batches: int = 20) -> dict:
    """Repeat run_aqi_calculation until nothing is pending (or max_batches)."""
    summary = {"calculated": 0, "valid": 0, "insufficient": 0, "remaining": 0,
               "sensors": {}, "errors": {}}
    for _ in range(max_batches):
        part = run_aqi_calculation(sensor_id, batch_size)
        for key in ("calculated", "valid", "insufficient"):
            summary[key] += part[key]
        for sid, n in part["sensors"].items():
            summary["sensors"][sid] = summary["sensors"].get(sid, 0) + n
        summary["errors"].update(part["errors"])
        summary["remaining"] = part["remaining"]
        if part["calculated"] == 0 or part["remaining"] == 0:
            break
    return summary
