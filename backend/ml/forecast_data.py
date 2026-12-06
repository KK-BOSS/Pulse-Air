"""Data preparation for AQI forecasting (offline, CPCB Anand Vihar hourly data).

Target: the hourly AQI proxy (highest CPCB sub-index over PM2.5, PM10, NO2, CO - the pollutants the sensor
measures) at +1, +3 and +6 hours. It is a proxy because the official AQI uses 24 h/8 h averages.
Input: the last 24 hours of the parameters chosen by correlation, plus hour-of-day (sin, cos).
Chronological split (train 2020-23, validation 2024, test 2025-26); a sample is used only when all its
input hours and its target hour are real (no filled-in values); scalers are fitted on train only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .correlation import sub_index
from .fault_data import POLLUTANTS, SPLITS, Scaler

HORIZONS = (1, 3, 6)
WINDOW = 24
AQI_POLLUTANTS = ("pm25", "pm10", "no2", "co")


def aqi_proxy(data: pd.DataFrame) -> pd.Series:
    subs = pd.DataFrame({p: sub_index(p, data[p]) for p in AQI_POLLUTANTS})
    return subs.max(axis=1, skipna=True).where(subs.notna().sum(axis=1) >= 3)


def time_features(index: pd.DatetimeIndex) -> np.ndarray:
    ang = 2 * np.pi * index.hour.to_numpy() / 24
    return np.stack([np.sin(ang), np.cos(ang)], axis=1)


def make_samples(data: pd.DataFrame, features, start: str, end: str, horizons=HORIZONS, window=WINDOW):
    """Returns X (N, window, F) raw, T (N, window, 2) time features, y (N, len(horizons)) AQI proxy, end_times."""
    part = data.loc[start:end]
    part = part[part.index < pd.Timestamp(end)]
    vals = part[list(features)].to_numpy(dtype="float64")
    tf = time_features(part.index)
    target = aqi_proxy(part).to_numpy(dtype="float64")
    ok = ~np.isnan(vals).any(axis=1)
    run = np.convolve(ok.astype(int), np.ones(window, dtype=int), mode="full")[: len(ok)]
    X, T, Y, E = [], [], [], []
    for e in np.where(run >= window)[0]:
        ys = [target[e + h] if e + h < len(target) else np.nan for h in horizons]
        if np.isnan(ys).any():
            continue
        X.append(vals[e - window + 1: e + 1]); T.append(tf[e - window + 1: e + 1]); Y.append(ys); E.append(part.index[e])
    if not X:
        return (np.empty((0, window, len(features))), np.empty((0, window, 2)), np.empty((0, len(horizons))), [])
    return np.stack(X), np.stack(T), np.array(Y), E


def flat_features(Z: np.ndarray, T: np.ndarray) -> np.ndarray:
    """Tabular input for tree/linear models: the whole scaled window flattened + time of day of the last hour."""
    return np.concatenate([Z.reshape(len(Z), -1), T[:, -1, :]], axis=1)


def metrics(y_true, y_pred) -> dict:
    err = y_pred - y_true
    ss_res, ss_tot = float((err ** 2).sum()), float(((y_true - y_true.mean()) ** 2).sum())
    return {"mae": float(np.abs(err).mean()), "rmse": float(np.sqrt((err ** 2).mean())),
            "r2": 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")}
