"""Data preparation for VAE fault detection (offline, CPCB Anand Vihar hourly files).

Rules kept from the project's master document:
  * the CSV files are only read, never modified;
  * splits are chronological (train < validation < test) and windows never cross a split border
    or a gap in the data;
  * the scaler is fitted on the training windows only (no look-ahead / leakage).
"""
from __future__ import annotations

import glob
import json
import os
import re

import numpy as np
import pandas as pd

# CSV column -> project name. SO2, O3, NH3 etc. are in the files but are NOT measured by the
# Pulse Air sensor, so they are kept only for the correlation analysis.
SENSOR_COLUMNS = {
    "PM2.5 (µg/m³)": "pm25", "PM10 (µg/m³)": "pm10", "CO (mg/m³)": "co",
    "NO2 (µg/m³)": "no2", "AT (°C)": "temperature", "RH (%)": "humidity",
}
EXTRA_COLUMNS = {"SO2 (µg/m³)": "so2", "Ozone (µg/m³)": "o3", "NH3 (µg/m³)": "nh3", "NO (µg/m³)": "no"}
POLLUTANTS = ("pm25", "pm10", "co", "no2")          # log-transformed before scaling
PM_CAP = 990.0                                       # instrument cap: not a real concentration
WINDOW_HOURS = 24

SPLITS = {"train": ("2020-01-01", "2024-01-01"),      # 2020-2023
          "val": ("2024-01-01", "2025-01-01"),        # 2024
          "test": ("2025-01-01", "2100-01-01")}       # 2025-2026


def load_station(db_dir: str, site: int = 301, include_extra: bool = False) -> pd.DataFrame:
    """Hourly DataFrame (index = IST timestamp) for one station, all years, sorted, no duplicates."""
    files = sorted(glob.glob(os.path.join(db_dir, f"Raw_Data_*_site_{site}_*.csv")))
    if not files:
        raise FileNotFoundError(f"No CSV files for site {site} in {db_dir}")
    newest = {}                                      # newest copy per year, like the importer
    for f in files:
        year = re.search(r"Raw_Data_(\d{4})_", os.path.basename(f)).group(1)
        newest[year] = f
    wanted = dict(SENSOR_COLUMNS, **(EXTRA_COLUMNS if include_extra else {}))
    frames = []
    for f in newest.values():
        df = pd.read_csv(f)
        df = df.rename(columns={c: wanted[c] for c in df.columns if c in wanted})
        df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
        frames.append(df[["Timestamp"] + [c for c in wanted.values() if c in df.columns]])
    data = pd.concat(frames).dropna(subset=["Timestamp"]).drop_duplicates("Timestamp").set_index("Timestamp").sort_index()
    data = data.apply(pd.to_numeric, errors="coerce")
    for col in ("pm25", "pm10"):
        data.loc[data[col] >= PM_CAP, col] = np.nan
    return data.asfreq("h")                          # explicit NaN rows for missing hours


def make_windows(data: pd.DataFrame, features, start: str, end: str, length: int = WINDOW_HOURS):
    """All windows of `length` consecutive complete hours inside [start, end). Returns (X, end_times)."""
    part = data.loc[start:end, list(features)]
    part = part[part.index < pd.Timestamp(end)]
    values = part.to_numpy(dtype="float64")
    ok = ~np.isnan(values).any(axis=1)
    # a window is valid when its last `length` rows are all complete
    run = np.convolve(ok.astype(int), np.ones(length, dtype=int), mode="full")[: len(ok)]
    ends = np.where(run >= length)[0]
    X = np.stack([values[e - length + 1: e + 1] for e in ends]) if len(ends) else np.empty((0, length, len(features)))
    return X, part.index[ends]


class Scaler:
    """log1p for pollutants, then (x - mean) / std. Fitted on training windows only."""

    def __init__(self, features, mean=None, std=None):
        self.features = list(features)
        self.mean = None if mean is None else np.asarray(mean, dtype="float64")
        self.std = None if std is None else np.asarray(std, dtype="float64")
        self._log = np.array([f in POLLUTANTS for f in self.features])

    def _pre(self, X):
        X = np.array(X, dtype="float64", copy=True)
        X[..., self._log] = np.log1p(np.clip(X[..., self._log], 0, None))
        return X

    def fit(self, X):
        flat = self._pre(X).reshape(-1, len(self.features))
        self.mean, self.std = flat.mean(axis=0), flat.std(axis=0)
        self.std[self.std < 1e-8] = 1.0
        return self

    def transform(self, X):
        return (self._pre(X) - self.mean) / self.std

    def inverse(self, Z):
        X = Z * self.std + self.mean
        X[..., self._log] = np.expm1(X[..., self._log])
        return X

    def to_dict(self):
        return {"features": self.features, "mean": self.mean.tolist(), "std": self.std.tolist()}

    @classmethod
    def from_dict(cls, d):
        return cls(d["features"], d["mean"], d["std"])


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, default=float)
