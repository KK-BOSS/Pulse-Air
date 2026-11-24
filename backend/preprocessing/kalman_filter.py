"""One-dimensional Kalman filter, implemented by hand.

Model (a "random walk" - the true value drifts slowly, and we only see it
through a noisy sensor):

    true value:   x_k = x_(k-1) + w      w ~ N(0, Q * dt)   process noise
    measurement:  z_k = x_k + v          v ~ N(0, R)        measurement noise

Each step has two phases:

  PREDICT   x_pred = x                       (best guess: nothing changed)
            P_pred = P + Q * dt              (uncertainty grows with time)

  UPDATE    K = P_pred / (P_pred + R)        Kalman gain, between 0 and 1
            x = x_pred + K * (z - x_pred)    blend prediction and measurement
            P = (1 - K) * P_pred             uncertainty shrinks

A large R (noisy sensor) gives a small K, so we trust the prediction.
A large Q (fast-changing air) gives a large K, so we follow the sensor.

Only past readings are ever used, so there is no look-ahead leakage.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional, Tuple


@dataclass
class KalmanResult:
    """What one step returns."""
    estimate: Optional[float]      # filtered value (None if no state exists yet)
    variance: Optional[float]      # P after the step
    gain: Optional[float]          # K (None when no measurement update happened)
    innovation: Optional[float]    # z - x_pred (None when no update happened)
    updated: bool                  # True if a measurement was used
    predicted_only: bool           # True if the value is a prediction (missing input)
    reset: bool                    # True if the filter (re)started on this step


class ScalarKalmanFilter:
    """Kalman filter for ONE parameter of ONE sensor."""

    def __init__(self, q_per_second: float, r: float, max_gap_seconds: float = 300.0):
        if q_per_second < 0 or r <= 0:
            raise ValueError("q_per_second must be >= 0 and r must be > 0")
        self.q = float(q_per_second)
        self.r = float(r)
        self.max_gap_seconds = float(max_gap_seconds)
        self.x: Optional[float] = None
        self.p: Optional[float] = None
        self.last_timestamp: Optional[datetime] = None   # last step of any kind
        self.last_update_timestamp: Optional[datetime] = None  # last real measurement
        self.n_updates = 0

    # ---- state save / restore (used to persist filters between runs) ----
    def dump_state(self) -> dict:
        return {
            "x": self.x, "p": self.p, "n_updates": self.n_updates,
            "last_timestamp": self.last_timestamp,
            "last_update_timestamp": self.last_update_timestamp,
        }

    def load_state(self, state: dict) -> None:
        self.x = state["x"]
        self.p = state["p"]
        self.n_updates = state.get("n_updates", 0)
        self.last_timestamp = state.get("last_timestamp")
        self.last_update_timestamp = state.get("last_update_timestamp")

    def inflate(self, variance: float) -> None:
        """Raise the uncertainty so the next update follows the measurement closely.

        Used when a level shift is confirmed: the old estimate is stale, so the
        filter should stop trusting it.
        """
        if self.p is not None:
            self.p = max(self.p, float(variance))   
    # ---- the filter ----
    @staticmethod
    def _is_valid(value) -> bool:
        return value is not None and isinstance(value, (int, float)) and math.isfinite(value)

    def _start(self, timestamp: datetime, z: float) -> KalmanResult:
        """(Re)initialise from a measurement: trust it, with uncertainty R."""
        self.x = float(z)
        self.p = self.r
        self.last_timestamp = timestamp
        self.last_update_timestamp = timestamp
        self.n_updates = 1
        return KalmanResult(self.x, self.p, None, None, True, False, True)

    def step(self, timestamp: datetime, measurement: Optional[float],
             r_scale: float = 1.0) -> KalmanResult:
        """Process one reading in time order.

        measurement=None / NaN / inf means "no usable value": the filter only
        predicts. r_scale > 1 makes this measurement count for less (used for
        suspected outliers without deleting them).
        """
        if r_scale <= 0:
            raise ValueError("r_scale must be > 0")
        if self.last_timestamp is not None and timestamp <= self.last_timestamp:
            raise ValueError("readings must arrive in strictly increasing time order")

        valid = self._is_valid(measurement)

        # No state yet: wait for the first valid measurement.
        if self.x is None:
            if not valid:
                return KalmanResult(None, None, None, None, False, False, False)
            return self._start(timestamp, measurement)

        # Long silence: the old state is stale, so restart instead of predicting.
        silence = (timestamp - self.last_update_timestamp).total_seconds()
        if silence > self.max_gap_seconds:
            if valid:
                return self._start(timestamp, measurement)
            self.x = self.p = self.last_update_timestamp = None
            self.last_timestamp = timestamp
            self.n_updates = 0
            return KalmanResult(None, None, None, None, False, False, True)

        # PREDICT
        dt = (timestamp - self.last_timestamp).total_seconds()
        p_pred = self.p + self.q * dt
        x_pred = self.x
        self.last_timestamp = timestamp

        if not valid:
            self.p = p_pred
            return KalmanResult(x_pred, p_pred, None, None, False, True, False)

        # UPDATE
        r_eff = self.r * r_scale
        gain = p_pred / (p_pred + r_eff)
        innovation = measurement - x_pred
        self.x = x_pred + gain * innovation
        self.p = (1.0 - gain) * p_pred
        self.last_update_timestamp = timestamp
        self.n_updates += 1
        return KalmanResult(self.x, self.p, gain, innovation, True, False, False)


# Starting values (variance units are the parameter's unit squared). These are
# starting points to be tuned against the real simulator noise.
DEFAULT_PARAMS: Dict[str, Tuple[float, float]] = {
    #               Q per second, R
    "pm25":        (0.05,   9.0),
    "pm10":        (0.10,  25.0),
    "co":          (0.00005, 0.0025),
    "no2":         (0.03,   4.0),
    "temperature": (0.0005, 0.04),
    "humidity":    (0.01,   1.0),
}


class KalmanBank:
    """Independent filters, one per (sensor_id, parameter)."""

    def __init__(self, params: Optional[Dict[str, Tuple[float, float]]] = None,
                 max_gap_seconds: float = 300.0):
        self.params = dict(params or DEFAULT_PARAMS)
        self.max_gap_seconds = max_gap_seconds
        self._filters: Dict[Tuple[str, str], ScalarKalmanFilter] = {}

    def get(self, sensor_id: str, parameter: str) -> ScalarKalmanFilter:
        if parameter not in self.params:
            raise KeyError(f"no Q/R configured for parameter '{parameter}'")
        key = (sensor_id, parameter)
        if key not in self._filters:
            q, r = self.params[parameter]
            self._filters[key] = ScalarKalmanFilter(q, r, self.max_gap_seconds)
        return self._filters[key]

    def step(self, sensor_id: str, parameter: str, timestamp: datetime,
             measurement: Optional[float], r_scale: float = 1.0) -> KalmanResult:
        return self.get(sensor_id, parameter).step(timestamp, measurement, r_scale)

    def dump_all(self) -> Dict[Tuple[str, str], dict]:
        return {k: f.dump_state() for k, f in self._filters.items()}

    def load(self, sensor_id: str, parameter: str, state: dict) -> None:
        self.get(sensor_id, parameter).load_state(state)