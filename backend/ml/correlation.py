"""Which parameters matter most for air quality? Decided by numbers, not by opinion.

For every hour we compute an AQI *proxy* = highest CPCB sub-index over the pollutants available
(sub-index by linear interpolation inside the CPCB bands, applied to the hourly value; the official
AQI uses 24 h / 8 h averages, so this is a proxy used only to rank parameters). Then:
  1. Spearman and Pearson correlation of every parameter with the AQI proxy;
  2. dominance: the share of hours in which each pollutant gives the highest sub-index;
  3. selection rule: keep a sensor-measurable parameter when |Spearman| >= 0.30 with the proxy
     OR it is the dominant pollutant in >= 5 % of hours.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# (concentration band edges, AQI edges). Bands: Good, Satisfactory, Moderate, Poor, Very poor, Severe.
BANDS = {
    "pm25": ([0, 30, 60, 90, 120, 250, 380], [0, 50, 100, 200, 300, 400, 500]),
    "pm10": ([0, 50, 100, 250, 350, 430, 510], [0, 50, 100, 200, 300, 400, 500]),
    "no2": ([0, 40, 80, 180, 280, 400, 520], [0, 50, 100, 200, 300, 400, 500]),
    "so2": ([0, 40, 80, 380, 800, 1600, 2400], [0, 50, 100, 200, 300, 400, 500]),
    "co": ([0, 1, 2, 10, 17, 34, 51], [0, 50, 100, 200, 300, 400, 500]),
    "o3": ([0, 50, 100, 168, 208, 748, 1288], [0, 50, 100, 200, 300, 400, 500]),
    "nh3": ([0, 200, 400, 800, 1200, 1800, 2400], [0, 50, 100, 200, 300, 400, 500]),
}
SENSOR_PARAMS = ("pm25", "pm10", "co", "no2", "temperature", "humidity")
MIN_ABS_SPEARMAN = 0.30
MIN_DOMINANCE = 0.05


def sub_index(name: str, values: pd.Series) -> pd.Series:
    conc, aqi = BANDS[name]
    return pd.Series(np.interp(values, conc, aqi, left=np.nan), index=values.index).where(values.notna())


def analyse(data: pd.DataFrame) -> dict:
    subs = pd.DataFrame({p: sub_index(p, data[p]) for p in BANDS if p in data})
    proxy = subs.max(axis=1, skipna=True).where(subs.notna().sum(axis=1) >= 3)
    valid = subs[proxy.notna()]
    dominant = valid.idxmax(axis=1)
    share = dominant.value_counts(normalize=True)
    rows = {}
    for col in data.columns:
        pair = pd.concat([data[col], proxy], axis=1).dropna()
        rows[col] = {
            "spearman": float(pair.iloc[:, 0].corr(pair.iloc[:, 1], method="spearman")),
            "pearson": float(pair.iloc[:, 0].corr(pair.iloc[:, 1], method="pearson")),
            "dominant_share": float(share.get(col, 0.0)),
            "n": int(len(pair)),
            "measured_by_pulse_air_sensor": col in SENSOR_PARAMS,
        }
    selected = [p for p in SENSOR_PARAMS if p in rows
                and (abs(rows[p]["spearman"]) >= MIN_ABS_SPEARMAN or rows[p]["dominant_share"] >= MIN_DOMINANCE)]
    corr_matrix = data[[c for c in SENSOR_PARAMS if c in data]].corr(method="spearman")
    return {"aqi_proxy_hours": int(proxy.notna().sum()), "parameters": rows, "selected": selected,
            "rule": f"|Spearman| >= {MIN_ABS_SPEARMAN} with AQI proxy or dominant in >= {MIN_DOMINANCE:.0%} of hours",
            "sensor_correlation_matrix": corr_matrix.round(3).to_dict()}
