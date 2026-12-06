"""AQI forecasting for stored sensors with the trained CNN-GRU (read-only; nothing in the database changes).

Same rules as fault detection: raw hourly means, complete clock hours only, and no guessing when fewer than 24
complete hours exist. The forecast is the hourly AQI PROXY (highest CPCB sub-index of PM2.5, PM10, NO2, CO), not the
official 24 h AQI.
"""
from __future__ import annotations

import json
import os
import threading

import numpy as np
import pandas as pd
import torch

from ml.fault_data import Scaler
from ml.fault_detector import ARTIFACT_DIR
from ml.forecast_data import AQI_POLLUTANTS, aqi_proxy, time_features
from ml.forecast_models import CNNGRU, predict
from services.fault_service import _load_hourly, _sensor_or_404
from utils.errors import APIError

IST = pd.Timedelta(hours=5, minutes=30)
CATEGORIES = ((50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor"), (1e9, "Severe"))
REPORT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "forecast", "metrics.json")

_lock = threading.Lock()
_loaded = None


def category_of(value: float) -> str:
    return next(name for limit, name in CATEGORIES if value <= limit)


def get_model():
    global _loaded
    with _lock:
        if _loaded is None:
            cfg_path = os.path.join(ARTIFACT_DIR, "forecast_config.json")
            if not os.path.isfile(cfg_path):
                raise APIError("MODEL_NOT_TRAINED", "The forecast model has not been trained. Run: python scripts/train_forecast.py", 503)
            cfg = json.load(open(cfg_path, encoding="utf-8"))
            model = CNNGRU(cfg["n_in"], len(cfg["horizons_h"]))
            model.load_state_dict(torch.load(os.path.join(ARTIFACT_DIR, "forecast_cnngru.pt"), map_location="cpu"))
            model.eval()
            _loaded = (model, Scaler.from_dict(cfg["scaler"]), cfg)
        return _loaded


def reset_model() -> None:
    global _loaded
    with _lock:
        _loaded = None


def forecast_window(window_raw: np.ndarray, end_hour_ist: pd.Timestamp) -> dict:
    """window_raw: (24, F) complete raw hourly values in the model's feature order."""
    model, scaler, cfg = get_model()
    feats = cfg["features"]
    frame = pd.DataFrame(window_raw[-1:, :], columns=feats)
    current = float(aqi_proxy(frame[list(AQI_POLLUTANTS)]).iloc[0])
    if np.isnan(current):
        return {"status": "INSUFFICIENT_DATA", "reason": "Current AQI proxy cannot be computed (fewer than 3 valid pollutants)."}
    idx = pd.date_range(end=end_hour_ist, periods=24, freq="h")
    z = scaler.transform(window_raw[None])[0]
    x = np.concatenate([z, time_features(idx), np.full((24, 1), current / 100.0)], axis=1)[None]
    delta = predict(model, x)[0] * np.asarray(cfg["y_std"]) + np.asarray(cfg["y_mean"])
    values = np.clip(current + delta, 0, 500)
    return {"status": "OK", "current_aqi_proxy": round(current, 1),
            "forecasts": [{"horizon_hours": int(h), "aqi_proxy": round(float(v), 1), "category": category_of(float(v))}
                          for h, v in zip(cfg["horizons_h"], values)]}


def forecast_sensor(sensor_id: str) -> dict:
    sensor = _sensor_or_404(sensor_id)
    _, _, cfg = get_model()
    frame = _load_hourly(sensor, cfg["features"], 0)
    base = {"sensor_id": sensor.sensor_id, "source": sensor.source,
            "data_origin": "SIMULATED" if sensor.source == "simulated" else "CPCB historical archive",
            "model": "CNN-GRU", "target": cfg["target"]}
    valid = frame.dropna(how="any") if not frame.empty else frame
    if frame.empty or valid.empty:
        return {**base, "status": "INSUFFICIENT_DATA", "window_end": None, "forecasts": [],
                "reason": "No complete hourly readings yet; 24 consecutive complete hours are needed."}
    window = frame.loc[:valid.index.max()].tail(24)
    if len(window) < 24 or window.isna().any().any():
        return {**base, "status": "INSUFFICIENT_DATA", "window_end": None, "forecasts": [],
                "reason": f"Only {int(window.notna().all(axis=1).sum())} complete consecutive hours; 24 are needed."}
    end_utc = window.index[-1]
    result = forecast_window(window.to_numpy(dtype="float64"), end_utc + IST)
    for f in result.get("forecasts", []):
        f["forecast_time"] = (end_utc + pd.Timedelta(hours=f["horizon_hours"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {**base, "window_end": end_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), **result}


def forecast_all() -> list:
    from models.sensor import Sensor
    return [forecast_sensor(s.sensor_id) for s in Sensor.query.order_by(Sensor.sensor_id).all()]


def comparison() -> dict:
    if not os.path.isfile(REPORT_PATH):
        raise APIError("EVALUATION_NOT_FOUND", "No forecast report yet. Run: python scripts/train_forecast.py", 404)
    return json.load(open(REPORT_PATH, encoding="utf-8"))
