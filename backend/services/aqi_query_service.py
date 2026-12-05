"""Read-only AQI queries for the API (current, history, details, stats)."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func

from aqi.aqi_categories import CATEGORY_COLORS
from aqi.breakpoints import load_breakpoints
from aqi.health_advisory import get_advisory
from database.db import db
from models import AQIRecord, Sensor

RESOLUTIONS = ("raw", "hourly", "daily")
_BUCKET_FORMAT = {"hourly": "%Y-%m-%d %H:00:00", "daily": "%Y-%m-%d 00:00:00"}


def _iso(value) -> Optional[str]:
    return value.isoformat() + "Z" if value else None


def _decorate(record: AQIRecord, location: Optional[str]) -> dict:
    data = record.to_dict()
    data["location"] = location
    data["color"] = CATEGORY_COLORS.get(record.aqi_category)
    data["advisory"] = get_advisory(record.aqi_category) if record.aqi_category else None
    return data


def _latest_per_sensor(sensor_id: Optional[str] = None):
    newest = (db.session.query(AQIRecord.sensor_id.label("sid"),
                               func.max(AQIRecord.timestamp).label("ts"))
              .group_by(AQIRecord.sensor_id).subquery())
    query = (db.session.query(AQIRecord, Sensor.location)
             .join(newest, (AQIRecord.sensor_id == newest.c.sid) & (AQIRecord.timestamp == newest.c.ts))
             .join(Sensor, Sensor.sensor_id == AQIRecord.sensor_id)
             .order_by(AQIRecord.sensor_id))
    if sensor_id:
        query = query.filter(AQIRecord.sensor_id == sensor_id)
    return query.all()


def get_current_aqi(sensor_id: Optional[str] = None) -> List[dict]:
    """The newest AQI record of each sensor (valid or insufficient)."""
    return [_decorate(rec, loc) for rec, loc in _latest_per_sensor(sensor_id)]


def get_aqi_history(params: dict, status: Optional[str] = None,
                    resolution: str = "raw") -> Tuple[List[dict], dict]:
    """Page of AQI history. 'hourly'/'daily' give the last VALID AQI of each hour/day."""
    if resolution not in RESOLUTIONS:
        raise ValueError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
    if status not in (None, "valid", "insufficient_data"):
        raise ValueError("status must be 'valid' or 'insufficient_data'")
    page, per_page = params["page"], params["per_page"]
    descending = params["order"] == "desc"

    def apply_filters(query):
        if params.get("sensor_id"):
            query = query.filter(AQIRecord.sensor_id == params["sensor_id"])
        if params.get("start_time"):
            query = query.filter(AQIRecord.timestamp >= params["start_time"])
        if params.get("end_time"):
            query = query.filter(AQIRecord.timestamp <= params["end_time"])
        return query

    if resolution == "raw":
        query = apply_filters(db.session.query(AQIRecord))
        if status:
            query = query.filter(AQIRecord.calculation_status == status)
        total = query.count()
        order = (AQIRecord.timestamp.desc(), AQIRecord.id.desc()) if descending else (AQIRecord.timestamp, AQIRecord.id)
        rows = query.order_by(*order).offset((page - 1) * per_page).limit(per_page).all()
        items = [r.to_dict() for r in rows]
    else:
        bucket = func.strftime(_BUCKET_FORMAT[resolution], AQIRecord.timestamp)
        last = apply_filters(
            db.session.query(AQIRecord.sensor_id.label("sid"), bucket.label("bucket"),
                             func.max(AQIRecord.timestamp).label("ts"))
            .filter(AQIRecord.calculation_status == "valid")
            .group_by(AQIRecord.sensor_id, bucket)).subquery()
        query = (db.session.query(AQIRecord, last.c.bucket)
                 .join(last, (AQIRecord.sensor_id == last.c.sid) & (AQIRecord.timestamp == last.c.ts)))
        total = query.count()
        order = (last.c.bucket.desc(), AQIRecord.sensor_id) if descending else (last.c.bucket, AQIRecord.sensor_id)
        rows = query.order_by(*order).offset((page - 1) * per_page).limit(per_page).all()
        items = [{"sensor_id": r.sensor_id, "bucket_start": b.replace(" ", "T") + "Z",
                  "overall_aqi": r.overall_aqi, "aqi_category": r.aqi_category,
                  "dominant_pollutant": r.dominant_pollutant,
                  "source_timestamp": _iso(r.timestamp)} for r, b in rows]
    meta = {"page": page, "per_page": per_page, "total": total,
            "pages": max(1, math.ceil(total / per_page)), "resolution": resolution}
    return items, meta


def get_aqi_details(sensor_id: str) -> Optional[dict]:
    """Full calculation behind a sensor's newest AQI record (None = nothing yet)."""
    found = _latest_per_sensor(sensor_id)
    if not found:
        return None
    record, location = found[0]
    table = load_breakpoints()
    details = record.details or {}
    windows = details.get("windows", {})
    statuses = details.get("pollutant_status", {})
    sub = record.to_dict()["sub_indices"]
    pollutants = {}
    for key, spec in table.pollutants.items():
        window = windows.get(key, {})
        pollutants[key] = {
            "label": spec.label, "unit": spec.unit, "status": statuses.get(key, "missing"),
            "sub_index": sub.get(key), "average_concentration": window.get("average"),
            "hours_of_data": window.get("hours", 0), "min_hours": spec.min_hours,
            "window_hours": spec.averaging_hours,
            "excluded_reason": details.get("excluded", {}).get(key),
        }
    return {
        "record": _decorate(record, location),
        "pollutants": pollutants,
        "not_measured": details.get("not_measured", []),
        "reasons": details.get("reasons", []),
        "notes": details.get("notes", []),
        "table_verified": details.get("table_verified", table.verified),
        "source": table.source.get("name"),
    }


def get_aqi_stats(sensor_id: Optional[str] = None) -> dict:
    """Summary over VALID records (insufficient ones have no AQI to summarise)."""
    def scoped(query):
        return query.filter(AQIRecord.sensor_id == sensor_id) if sensor_id else query

    total = scoped(db.session.query(func.count(AQIRecord.id))).scalar() or 0
    valid_q = scoped(db.session.query(AQIRecord)).filter(AQIRecord.calculation_status == "valid")
    valid_count = valid_q.count()
    highest = lowest = average = None
    dominant = None
    if valid_count:
        highest, lowest, avg = scoped(db.session.query(
            func.max(AQIRecord.overall_aqi), func.min(AQIRecord.overall_aqi),
            func.avg(AQIRecord.overall_aqi))).filter(AQIRecord.calculation_status == "valid").one()
        average = round(float(avg), 1)
        top = (scoped(db.session.query(AQIRecord.dominant_pollutant, func.count(AQIRecord.id).label("n")))
               .filter(AQIRecord.calculation_status == "valid")
               .group_by(AQIRecord.dominant_pollutant)
               .order_by(func.count(AQIRecord.id).desc(), AQIRecord.dominant_pollutant).first())
        dominant = top[0] if top else None
    newest = (scoped(db.session.query(AQIRecord))
              .order_by(AQIRecord.timestamp.desc(), AQIRecord.id.desc()).first())
    latest_calc = scoped(db.session.query(func.max(AQIRecord.created_at))).scalar()
    return {
        "sensor_id": sensor_id,
        "records": total, "valid_records": valid_count, "insufficient_records": total - valid_count,
        "current_aqi": newest.overall_aqi if newest else None,
        "current_category": newest.aqi_category if newest else None,
        "current_status": newest.calculation_status if newest else None,
        "highest_aqi": highest, "lowest_aqi": lowest, "average_aqi": average,
        "dominant_pollutant": dominant,
        "latest_record_time": _iso(newest.timestamp) if newest else None,
        "latest_calculation_time": _iso(latest_calc),
    }