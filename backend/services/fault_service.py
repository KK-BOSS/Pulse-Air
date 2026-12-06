"""Fault / anomaly analysis of stored sensor data (read-only: nothing in the database is changed).

The VAE and the rules look at the RAW hourly means (not the Kalman-filtered values), because filtering
would smooth away the very spikes and freezes we are looking for. Only complete clock hours count:
an hour needs the same minimum number of readings as the AQI engine uses for that sensor source.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import timedelta

import numpy as np
import pandas as pd
from flask import current_app

from database.db import db
from ml.fault_detector import ARTIFACT_DIR, FaultDetector
from models.processed_reading import ProcessedReading
from models.sensor import Sensor
from utils.errors import APIError

WINDOW = 24
MAX_HISTORY_HOURS = 240
DEFAULT_MIN_READINGS = 6
REPORT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "vae", "metrics.json")

_lock = threading.Lock()
_detector = None


def get_detector() -> FaultDetector:
    """Load the trained VAE once. A clear 503 tells the user to train it if the files are missing."""
    global _detector
    with _lock:
        if _detector is None:
            if not os.path.isfile(os.path.join(ARTIFACT_DIR, "config.json")):
                raise APIError("MODEL_NOT_TRAINED",
                               "The VAE has not been trained yet. Run: python scripts/train_vae.py", 503)
            _detector = FaultDetector.load()
        return _detector


def reset_detector() -> None:
    global _detector
    with _lock:
        _detector = None


def min_readings_for(source: str) -> int:
    table = current_app.config.get("AQI_MIN_READINGS_PER_HOUR_BY_SOURCE", {}) or {}
    return int(table.get(source, current_app.config.get("AQI_MIN_READINGS_PER_HOUR", DEFAULT_MIN_READINGS)))


def hourly_frame(rows, features, min_readings: int) -> pd.DataFrame:
    """rows: iterable of dicts with 'timestamp' and the raw parameter names. Returns clock-hour means;
    an hour with fewer than `min_readings` values of a parameter is NaN (never filled in)."""
    df = pd.DataFrame(list(rows))
    if df.empty:
        return pd.DataFrame(columns=list(features), index=pd.DatetimeIndex([], name="hour"))
    df["hour"] = pd.to_datetime(df["timestamp"]).dt.floor("h")
    grouped = df.groupby("hour")[list(features)]
    mean, count = grouped.mean(), grouped.count()
    mean = mean.where(count >= min_readings)
    return mean.reindex(pd.date_range(mean.index.min(), mean.index.max(), freq="h", name="hour"))


def _sensor_or_404(sensor_id: str) -> Sensor:
    sensor = Sensor.query.filter_by(sensor_id=sensor_id).first()
    if sensor is None:
        raise APIError("SENSOR_NOT_FOUND", f"Sensor '{sensor_id}' does not exist.", 404)
    return sensor


def _load_hourly(sensor: Sensor, features, hours_back: int) -> pd.DataFrame:
    latest = db.session.query(db.func.max(ProcessedReading.timestamp)).filter(
        ProcessedReading.sensor_id == sensor.sensor_id).scalar()
    if latest is None:
        return pd.DataFrame(columns=list(features))
    cutoff = latest - timedelta(hours=hours_back + WINDOW + 1)
    cols = [getattr(ProcessedReading, f"raw_{f}") for f in features]
    query = (db.session.query(ProcessedReading.timestamp, *cols)
             .filter(ProcessedReading.sensor_id == sensor.sensor_id, ProcessedReading.timestamp >= cutoff))
    rows = [dict(zip(["timestamp", *features], r)) for r in query]
    return hourly_frame(rows, features, min_readings_for(sensor.source))


def _public(result: dict) -> dict:
    out = dict(result)
    for key in ("score", "threshold", "score_ratio"):
        if out.get(key) is not None:
            out[key] = round(float(out[key]), 3)
    return out


def analyse_sensor(sensor_id: str) -> dict:
    sensor = _sensor_or_404(sensor_id)
    det = get_detector()
    frame = _load_hourly(sensor, det.features, 0)
    base = {"sensor_id": sensor.sensor_id, "location": getattr(sensor, "location", None),
            "source": sensor.source, "features": det.features,
            "data_origin": "SIMULATED" if sensor.source == "simulated" else "CPCB historical archive"}
    if frame.empty:
        return {**base, **_public(det.analyse_window(None)), "window_end": None}
    valid = frame.dropna(how="any")
    if valid.empty:
        window = frame.tail(WINDOW).to_numpy(dtype="float64")
    else:
        window = frame.loc[:valid.index.max()].tail(WINDOW).to_numpy(dtype="float64")   # end at last complete hour
    end = (valid.index.max() if not valid.empty else frame.index.max())
    result = det.analyse_window(window)
    return {**base, **_public(result), "window_end": pd.Timestamp(end).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window_hours": WINDOW}


def analyse_all() -> list:
    sensors = Sensor.query.order_by(Sensor.sensor_id).all()
    return [analyse_sensor(s.sensor_id) for s in sensors]


def history(sensor_id: str, hours: int) -> dict:
    hours = max(1, min(int(hours), MAX_HISTORY_HOURS))
    sensor = _sensor_or_404(sensor_id)
    det = get_detector()
    frame = _load_hourly(sensor, det.features, hours)
    values = frame.to_numpy(dtype="float64") if not frame.empty else np.empty((0, len(det.features)))
    timeline = []
    for end in range(max(WINDOW - 1, len(values) - hours), len(values)):
        win = values[end - WINDOW + 1:end + 1]
        r = det.analyse_window(win)
        timeline.append({"time": frame.index[end].strftime("%Y-%m-%dT%H:%M:%SZ"), "status": r["status"],
                         "severity": r["severity"], "score": None if r["score"] is None else round(float(r["score"]), 3),
                         "threshold": round(float(det.threshold), 3),
                         "findings": [{"type": f["type"], "feature": f["feature"]} for f in r["findings"]]})
    counts = pd.Series([t["status"] for t in timeline]).value_counts().to_dict()
    return {"sensor_id": sensor.sensor_id, "source": sensor.source, "hours_requested": hours,
            "points": timeline, "counts": counts}


def model_info() -> dict:
    det = get_detector()
    info = {"features": det.features, "threshold": det.threshold, "window_hours": WINDOW,
            "rules": det.cfg["rules"], "severity_rule": det.cfg["severity_rule"], "trained_on": det.cfg["trained_on"],
            "site": det.cfg["site"], "splits": det.cfg["splits"],
            "disclaimer": "A high score means an unusual pattern. It is not proof of hardware damage."}
    return info


def evaluation() -> dict:
    if not os.path.isfile(REPORT_PATH):
        raise APIError("EVALUATION_NOT_FOUND", "No evaluation report yet. Run: python scripts/train_vae.py", 404)
    with open(REPORT_PATH, encoding="utf-8") as fh:
        return json.load(fh)
