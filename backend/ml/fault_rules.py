"""Rule-based sensor-fault checks (transparent, no ML). Run on a 24-hour window of one sensor.

stuck   a parameter repeats the exact same value for too many consecutive hours;
spike   one hour jumps far away from the average of its two neighbours (in scaled/log space);
drift   the VAE residual of a parameter keeps the same sign and a large size for the last 12 hours
        (the sensor reads persistently higher/lower than the VAE expects: offset or drift);
missing too many hours are missing, so no judgement is possible (INSUFFICIENT_DATA).

Thresholds are calibrated on clean validation data (see scripts/train_vae.py) and stored with
the model, never hard-coded in the API.
"""
from __future__ import annotations

import numpy as np

# consecutive identical hours that count as "stuck". CO is reported with very coarse resolution, so it
# needs a longer run; temperature repeats overnight.
DEFAULT_STUCK_HOURS = {"pm25": 6, "pm10": 6, "no2": 6, "co": 24, "temperature": 10}
DRIFT_HOURS = 12
MAX_MISSING_FRACTION = 0.25


def longest_run(x: np.ndarray) -> int:
    """Longest run of identical consecutive values (NaN never counts as a run)."""
    best = cur = 1
    for a, b in zip(x[:-1], x[1:]):
        cur = cur + 1 if (a == b and not np.isnan(a)) else 1
        best = max(best, cur)
    return best if len(x) else 0


def check_missing(window_raw: np.ndarray, n_hours: int = 24):
    """True if the window is too incomplete to judge. window_raw may be shorter than n_hours."""
    have = 0 if window_raw is None else int((~np.isnan(window_raw).any(axis=1)).sum())
    return have < n_hours * (1 - MAX_MISSING_FRACTION) or (window_raw is not None and len(window_raw) < n_hours)


def check_stuck(window_raw, features, stuck_hours=None):
    limits = stuck_hours or DEFAULT_STUCK_HOURS
    out = []
    for j, f in enumerate(features):
        run = longest_run(window_raw[:, j])
        if run >= limits.get(f, 6):
            out.append({"type": "stuck", "feature": f, "hours": int(run),
                        "detail": f"{f} repeated the same value for {run} consecutive hours"})
    return out


def check_spike(z_window, features, sigma_jump, k):
    """z_window: scaled window (24, F). A spike is a jump (hour vs the mean of its two neighbours) that is
    k times bigger than the window's own typical jump (median), but never judged against less than the
    long-run robust jump size sigma_jump. Using the window's own variability keeps volatile smog days from
    raising false alarms."""
    d = np.abs(z_window[1:-1] - 0.5 * (z_window[:-2] + z_window[2:]))
    scale = np.maximum(np.median(d, axis=0), np.asarray(sigma_jump))
    ratio = d / scale
    out = []
    for j, f in enumerate(features):
        t = int(np.argmax(ratio[:, j]))
        if ratio[t, j] > k:
            out.append({"type": "spike", "feature": f, "hour_index": t + 1, "size": float(ratio[t, j]),
                        "detail": f"{f} jumped {ratio[t, j]:.0f}x its usual hour-to-hour change at hour {t + 1} of the window"})
    return out


def check_drift(resid_window, features, sigma_res, c):
    """resid_window: scaled (reading - VAE reconstruction), shape (24, F)."""
    last = resid_window[-DRIFT_HOURS:]
    out = []
    for j, f in enumerate(features):
        col = last[:, j]
        same_sign = bool(np.all(col > 0) or np.all(col < 0))
        level = abs(col.mean()) / sigma_res[j]
        if same_sign and level > c:
            out.append({"type": "drift", "feature": f, "size": float(level),
                        "detail": f"{f} stayed {'above' if col.mean() > 0 else 'below'} the expected value "
                                  f"for {DRIFT_HOURS} hours ({level:.1f}x the usual deviation)"})
    return out


def sigma_jump_from(Z):
    """Robust (MAD) scale of the neighbour jump, per feature, from clean training windows Z (N, 24, F)."""
    d = (Z[:, 1:-1] - 0.5 * (Z[:, :-2] + Z[:, 2:])).reshape(-1, Z.shape[2])
    med = np.median(d, axis=0)
    return 1.4826 * np.median(np.abs(d - med), axis=0)
