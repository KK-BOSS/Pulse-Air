"""Build a statistical profile of Delhi air quality from the CPCB hourly CSV files.

Read-only: it never modifies the CSV files. The profile (month x hour-of-day statistics,
hour-to-hour variability, persistence and PM2.5 band frequencies) is used to calibrate the
simulator so that simulated sensors vary like real Delhi stations instead of staying "Good".

Run from the backend folder:
    python scripts/profile_cpcb.py
    python scripts/profile_cpcb.py --db-dir ..\\Database --out ..\\simulator\\delhi_profile.json
Times stay in IST (local time), because the daily pattern follows local time.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = {
    "PM2.5 (µg/m³)": "pm25",
    "PM10 (µg/m³)": "pm10",
    "CO (mg/m³)": "co",
    "NO2 (µg/m³)": "no2",
    "AT (°C)": "temperature",
    "RH (%)": "humidity",
}
POLLUTANTS = ("pm25", "pm10", "co", "no2")
SATURATION = {"pm25": 990.0, "pm10": 990.0}   # instrument cap near 998-1000
FILE_RE = re.compile(r"Raw_Data_(\d{4})_site_(\d+)_")
PM25_BANDS = [(0, 30), (30, 60), (60, 90), (90, 120), (120, 250), (250, 10_000)]


def find_files(folder: Path, sites):
    """One file per (site, year): the newest, so accidental duplicate copies are ignored."""
    chosen = {}
    for path in folder.glob("*Raw_Data_*_site_*_1Hr.csv"):
        match = FILE_RE.search(path.name)
        if not match or int(match.group(2)) not in sites:
            continue
        key = (int(match.group(2)), int(match.group(1)))
        if key not in chosen or path.stat().st_mtime > chosen[key].stat().st_mtime:
            chosen[key] = path
    return chosen


def load_station(files, site):
    frames = []
    for (s, _year), path in sorted(files.items()):
        if s != site:
            continue
        frames.append(pd.read_csv(path, na_values=["NA", "", "None"], low_memory=False))
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
    df = df.dropna(subset=["Timestamp"]).drop_duplicates("Timestamp").sort_values("Timestamp")
    df = df.set_index("Timestamp")
    out = pd.DataFrame(index=df.index)
    for raw, name in COLUMNS.items():
        out[name] = pd.to_numeric(df.get(raw), errors="coerce")
    for name, cap in SATURATION.items():          # saturated readings are not real air
        out.loc[out[name] >= cap, name] = np.nan
    out = out.where(out >= 0)                      # negative values are invalid
    return out


def cell_stats(values: pd.Series, log: bool):
    values = values.dropna()
    if len(values) < 20:
        return None
    if log:
        values = values[values > 0]
        if len(values) < 20:
            return None
    q = values.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    result = {f"p{int(k * 100):02d}": round(float(v), 3) for k, v in q.items()}
    result["n"] = int(len(values))
    if log:
        logs = np.log(values)
        result["log_mean"] = round(float(logs.mean()), 4)
        result["log_std"] = round(float(logs.std()), 4)
    else:
        result["mean"] = round(float(values.mean()), 3)
        result["std"] = round(float(values.std()), 3)
    return result


def variability(series: pd.Series, log: bool):
    """Hour-to-hour change size and persistence (lag-1 autocorrelation) on consecutive hours."""
    s = series.copy()
    if log:
        s = np.log(s.where(s > 0))
    step = s.diff()
    consecutive = s.notna() & s.shift(1).notna()
    changes = step[consecutive]
    anomalies = s - s.groupby([s.index.month, s.index.hour]).transform("mean")
    pair = pd.concat([anomalies, anomalies.shift(1)], axis=1).dropna()
    autocorr = float(pair.corr().iloc[0, 1]) if len(pair) > 50 else None
    return {
        "hourly_change_std": round(float(changes.std()), 4) if len(changes) > 50 else None,
        "anomaly_autocorr_lag1": round(autocorr, 4) if autocorr is not None else None,
        "anomaly_std": round(float(anomalies.std()), 4),
    }


def profile_station(df):
    info = {"rows": int(len(df)),
            "first": df.index.min().isoformat(), "last": df.index.max().isoformat(),
            "coverage": {c: round(float(df[c].notna().mean()), 3) for c in df.columns}}
    cells = {}
    for name in df.columns:
        log = name in POLLUTANTS
        by_cell = {}
        for month in range(1, 13):
            for hour in range(24):
                mask = (df.index.month == month) & (df.index.hour == hour)
                stats = cell_stats(df.loc[mask, name], log)
                if stats:
                    by_cell[f"{month:02d}-{hour:02d}"] = stats
        cells[name] = by_cell
    info["month_hour"] = cells
    info["variability"] = {n: variability(df[n], n in POLLUTANTS) for n in df.columns}
    pm25 = df["pm25"].dropna()
    info["pm25_band_share"] = {
        f"{lo}-{hi}": round(float(((pm25 >= lo) & (pm25 < hi)).mean()), 4) for lo, hi in PM25_BANDS}
    ratio = (df["pm10"] / df["pm25"]).replace([np.inf, -np.inf], np.nan).dropna()
    ratio = ratio[(ratio > 0) & (ratio < 20)]
    info["pm10_over_pm25"] = {"median": round(float(ratio.median()), 3),
                              "p05": round(float(ratio.quantile(0.05)), 3),
                              "p95": round(float(ratio.quantile(0.95)), 3)}
    monthly = df["pm25"].groupby(df.index.month).median()
    info["pm25_monthly_median"] = {f"{int(m):02d}": round(float(v), 1) for m, v in monthly.items()}
    return info


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-dir", type=Path, default=here.parents[1] / "Database")
    parser.add_argument("--out", type=Path, default=here.parents[1] / "simulator" / "delhi_profile.json")
    parser.add_argument("--sites", type=int, nargs="+", default=[301, 1420, 5393])
    args = parser.parse_args()

    if not args.db_dir.is_dir():
        sys.exit(f"Folder not found: {args.db_dir}")
    files = find_files(args.db_dir, set(args.sites))
    if not files:
        sys.exit("No matching CPCB files found.")

    stations = {}
    for site in args.sites:
        df = load_station(files, site)
        if df is None:
            print(f"site {site}: no files, skipped")
            continue
        stations[str(site)] = profile_station(df)
        years = sorted(y for s, y in files if s == site)
        print(f"site {site}: {len(df)} rows, years {years[0]}-{years[-1]}")

    profile = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "CPCB hourly station files (read-only)",
        "timezone": "IST (local time)",
        "note": "Statistics of real measurements; pollutants use log-space statistics.",
        "stations": stations,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(profile, indent=1), encoding="utf-8")
    print(f"profile written to {args.out}")


if __name__ == "__main__":
    main()
