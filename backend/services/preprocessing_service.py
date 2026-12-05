"""Preprocessing service: raw readings -> processed readings.

Reads from `air_quality_readings` (never writes to it) and writes to
`processed_readings` and `filter_states`. Each sensor is handled in its own
transaction, so a failure in one sensor cannot leave another half-done.
"""
from __future__ import annotations

import logging
from collections import Counter
from typing import Dict, List, Optional

from flask import current_app
from sqlalchemy import func

from database.db import db
from models import AirQualityReading, FilterState, ProcessedReading, Sensor
from models.sensor import SOURCE_SIMULATED
from preprocessing.data_quality import RawPoint
from preprocessing.processor import ReadingProcessor

log = logging.getLogger(__name__)

PARAMETERS = ("pm25", "pm10", "co", "no2", "temperature", "humidity")
LATE_ARRIVAL = "late_arrival"
READING_KEY = "_reading"      # flags that belong to the whole reading
SATURATED = "saturated"       # value sits at the instrument cap, so it is not a real reading


# ---------------------------------------------------------------- settings --
def _setting(name: str, default):
    return current_app.config.get(name, default)


def source_settings(source: str = SOURCE_SIMULATED) -> dict:
    """Preprocessing settings for one kind of sensor.

    Simulated sensors use the flat PREPROCESSING_* settings (readings every few seconds).
    A source listed in PREPROCESSING_BY_SOURCE overrides them; archive stations report one
    reading per hour, so their time limits, noise levels and cap values differ.
    """
    settings = {
        "max_gap_seconds": _setting("PREPROCESSING_MAX_GAP_SECONDS", 300),
        "max_consecutive_predictions": _setting("PREPROCESSING_MAX_CONSECUTIVE_PREDICTIONS", 6),
        "outlier_r_scale": _setting("PREPROCESSING_OUTLIER_R_SCALE", 10.0),
        "level_shift_boost": _setting("PREPROCESSING_LEVEL_SHIFT_BOOST", 10.0),
        "outlier_method": _setting("PREPROCESSING_OUTLIER_METHOD", "mad"),
        "outlier_window": _setting("PREPROCESSING_OUTLIER_WINDOW", 60),
        "outlier_min_history": _setting("PREPROCESSING_OUTLIER_MIN_HISTORY", 15),
        "outlier_threshold": _setting("PREPROCESSING_OUTLIER_THRESHOLD", 5.0),
        "outlier_persist": _setting("PREPROCESSING_OUTLIER_PERSIST", 5),
        "kalman_params": None,          # None = the built-in defaults (tuned for the simulator)
        "saturation_limits": {},        # parameter -> value at or above which it is an instrument cap
    }
    settings.update(_setting("PREPROCESSING_BY_SOURCE", {}).get(source, {}))
    return settings


def build_processor(source: str = SOURCE_SIMULATED) -> ReadingProcessor:
    s = source_settings(source)
    extra = {"kalman_params": s["kalman_params"]} if s["kalman_params"] else {}
    return ReadingProcessor(
        parameters=PARAMETERS,
        max_gap_seconds=s["max_gap_seconds"],
        max_consecutive_predictions=s["max_consecutive_predictions"],
        outlier_r_scale=s["outlier_r_scale"],
        level_shift_boost=s["level_shift_boost"],
        outlier_kwargs={
            "method": s["outlier_method"],
            "window": s["outlier_window"],
            "min_history": s["outlier_min_history"],
            "threshold": s["outlier_threshold"],
            "persist_count": s["outlier_persist"],
        },
        **extra,
    )


# ------------------------------------------------------------ state <-> DB --
def _load_states(processor: ReadingProcessor, sensor_id: str) -> None:
    state = {"kalman": {}, "outliers": {}, "missing": {}}
    for row in FilterState.query.filter_by(sensor_id=sensor_id).all():
        key = (row.sensor_id, row.parameter)
        state["kalman"][key] = {
            "x": row.kalman_x, "p": row.kalman_p, "n_updates": row.n_updates,
            "last_timestamp": row.last_timestamp,
            "last_update_timestamp": row.last_update_timestamp,
        }
        state["outliers"][key] = row.outlier_state or {"history": [], "consecutive": 0}
        state["missing"][key] = row.missing_run
    processor.load_state(state)


def _save_states(processor: ReadingProcessor, sensor_id: str) -> None:
    dumped = processor.dump_state()
    existing = {r.parameter: r for r in FilterState.query.filter_by(sensor_id=sensor_id)}
    for (sid, parameter), kst in dumped["kalman"].items():
        if sid != sensor_id:
            continue
        row = existing.get(parameter)
        if row is None:
            row = FilterState(sensor_id=sid, parameter=parameter)
            db.session.add(row)
        row.kalman_x = kst["x"]
        row.kalman_p = kst["p"]
        row.n_updates = kst["n_updates"]
        row.last_timestamp = kst["last_timestamp"]
        row.last_update_timestamp = kst["last_update_timestamp"]
        row.outlier_state = dumped["outliers"].get((sid, parameter))
        row.missing_run = dumped["missing"].get((sid, parameter), 0)


# ----------------------------------------------------------------- queries --
def _unprocessed_query(sensor_id: Optional[str] = None):
    q = (db.session.query(AirQualityReading)
         .outerjoin(ProcessedReading, ProcessedReading.raw_reading_id == AirQualityReading.id)
         .filter(ProcessedReading.id.is_(None)))
    if sensor_id:
        q = q.filter(AirQualityReading.sensor_id == sensor_id)
    return q


def count_unprocessed(sensor_id: Optional[str] = None) -> int:
    return _unprocessed_query(sensor_id).count()


def _sensors_with_backlog(sensor_id: Optional[str]) -> List[str]:
    q = (db.session.query(AirQualityReading.sensor_id)
         .outerjoin(ProcessedReading, ProcessedReading.raw_reading_id == AirQualityReading.id)
         .filter(ProcessedReading.id.is_(None)))
    if sensor_id:
        q = q.filter(AirQualityReading.sensor_id == sensor_id)
    return sorted(r[0] for r in q.distinct())


def _row_from_raw(raw: AirQualityReading) -> Dict[str, object]:
    return {
        "raw_reading_id": raw.id, "reading_id": raw.reading_id,
        "sensor_id": raw.sensor_id, "timestamp": raw.timestamp,
        **{f"raw_{p}": getattr(raw, p) for p in PARAMETERS},
    }


# ------------------------------------------------------------------ worker --
def _process_sensor(sensor_id: str, batch_size: int) -> dict:
    sensor = Sensor.query.filter_by(sensor_id=sensor_id).first()
    source = sensor.source if sensor else SOURCE_SIMULATED
    processor = build_processor(source)
    saturation_limits = source_settings(source)["saturation_limits"]
    _load_states(processor, sensor_id)

    rows = (_unprocessed_query(sensor_id)
            .order_by(AirQualityReading.timestamp, AirQualityReading.id)
            .limit(batch_size).all())
    last_done = (db.session.query(func.max(ProcessedReading.timestamp))
                 .filter(ProcessedReading.sensor_id == sensor_id).scalar())

    is_late = [last_done is not None and r.timestamp <= last_done for r in rows]
    late = [r for r, flag in zip(rows, is_late) if flag]
    fresh = [r for r, flag in zip(rows, is_late) if not flag]
    by_reading_id = {r.reading_id: r for r in fresh}

    # A value at the instrument cap (for example PM2.5 near 998 ug/m3) is not a real measurement.
    # The filter treats it as missing; the stored raw value is left untouched and the processed
    # row carries a "saturated" flag so the reason is visible.
    saturated: Dict[str, List[str]] = {}

    def usable(raw, parameter):
        value = getattr(raw, parameter)
        limit = saturation_limits.get(parameter)
        if value is not None and limit is not None and value >= limit:
            saturated.setdefault(raw.reading_id, []).append(parameter)
            return None
        return value

    points = [RawPoint(r.reading_id, r.timestamp, {p: usable(r, p) for p in PARAMETERS})
              for r in fresh]
    processed, issues = processor.process_batch(sensor_id, points)
    issue_flags: Dict[str, List[str]] = {}
    for issue in issues:
        issue_flags.setdefault(issue.reading_id, []).append(issue.kind)

    statuses = Counter()
    for pp in processed:
        raw = by_reading_id[pp.reading_id]
        flags = {p: f for p, f in pp.flags.items() if f}
        for parameter in saturated.get(pp.reading_id, ()):
            flags[parameter] = list(flags.get(parameter, ())) + [SATURATED]
        if pp.reading_id in issue_flags:
            flags[READING_KEY] = issue_flags[pp.reading_id]
        db.session.add(ProcessedReading(
            **_row_from_raw(raw),
            **{f"filtered_{p}": pp.filtered.get(p) for p in PARAMETERS},
            quality_status=pp.status, quality_flags=flags or None,
        ))
        statuses[pp.status] += 1

    # Readings older than what the filter has already seen cannot be filtered
    # without looking backwards in time. They are recorded, not silently lost.
    for raw in late:
        db.session.add(ProcessedReading(
            **_row_from_raw(raw),
            **{f"filtered_{p}": None for p in PARAMETERS},
            quality_status="poor", quality_flags={READING_KEY: [LATE_ARRIVAL]},
        ))
        statuses["poor"] += 1

    _save_states(processor, sensor_id)
    db.session.commit()                      # rows + filter states together
    return {"processed": len(processed), "late_arrival": len(late),
            "statuses": dict(statuses)}


# --------------------------------------------------------------- public API --
def run_preprocessing(sensor_id: Optional[str] = None,
                      batch_size: Optional[int] = None) -> dict:
    """Process up to `batch_size` unprocessed readings per sensor."""
    batch_size = batch_size or _setting("PREPROCESSING_BATCH_SIZE", 1000)
    summary = {"sensors": {}, "errors": {}, "total_processed": 0, "total_late_arrival": 0}
    for sid in _sensors_with_backlog(sensor_id):
        try:
            result = _process_sensor(sid, batch_size)
        except Exception as exc:             # one sensor must not block the rest
            db.session.rollback()
            log.exception("preprocessing failed for %s", sid)
            summary["errors"][sid] = str(exc)
            continue
        summary["sensors"][sid] = result
        summary["total_processed"] += result["processed"]
        summary["total_late_arrival"] += result["late_arrival"]
    summary["remaining_unprocessed"] = count_unprocessed(sensor_id)
    return summary


def run_until_done(sensor_id: Optional[str] = None, batch_size: Optional[int] = None,
                   max_batches: int = 20) -> dict:
    """Repeat run_preprocessing until the backlog is empty or no progress is made."""
    total = {"sensors": {}, "errors": {}, "total_processed": 0,
             "total_late_arrival": 0, "batches": 0}
    summary = {"remaining_unprocessed": count_unprocessed(sensor_id)}
    for _ in range(max_batches):
        if summary["remaining_unprocessed"] == 0:
            break
        summary = run_preprocessing(sensor_id, batch_size)
        total["batches"] += 1
        total["errors"].update(summary["errors"])
        for sid, result in summary["sensors"].items():
            agg = total["sensors"].setdefault(
                sid, {"processed": 0, "late_arrival": 0, "statuses": {}})
            agg["processed"] += result["processed"]
            agg["late_arrival"] += result["late_arrival"]
            for status, n in result["statuses"].items():
                agg["statuses"][status] = agg["statuses"].get(status, 0) + n
        total["total_processed"] += summary["total_processed"]
        total["total_late_arrival"] += summary["total_late_arrival"]
        if summary["total_processed"] + summary["total_late_arrival"] == 0:
            break                                  # no progress (e.g. errors): stop
    total["remaining_unprocessed"] = summary["remaining_unprocessed"]
    return total
