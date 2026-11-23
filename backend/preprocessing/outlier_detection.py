"""Streaming outlier detection that only looks at PAST readings.

An outlier is flagged, never deleted: a real pollution spike is data, not
noise. If a "spike" persists for several readings it is re-labelled a
level shift (a genuine change in the air), so the flag does not stick forever.
"""
from __future__ import annotations

import statistics
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

MAD_TO_SIGMA = 1.4826   # makes MAD comparable to a standard deviation


@dataclass
class OutlierVerdict:
    is_outlier: bool
    level_shift: bool = False
    score: Optional[float] = None   # robust z-score (mad) or distance in IQRs (iqr)


class RollingOutlierDetector:
    """One detector per (sensor, parameter)."""

    def __init__(self, method: str = "mad", window: int = 60, min_history: int = 15,
                 threshold: float = 5.0, min_scale: float = 1e-6, persist_count: int = 5):
        if method not in ("mad", "iqr"):
            raise ValueError("method must be 'mad' or 'iqr'")
        if min_history < 4 or window < min_history:
            raise ValueError("need min_history >= 4 and window >= min_history")
        self.method = method
        self.threshold = threshold
        self.min_scale = min_scale
        self.min_history = min_history
        self.persist_count = persist_count
        self.history: Deque[float] = deque(maxlen=window)
        self.consecutive = 0

    def check(self, value: Optional[float]) -> OutlierVerdict:
        """Judge a value against the past window, then add it to the window."""
        if value is None:
            return OutlierVerdict(False)
        verdict = self._judge(value)
        if verdict.is_outlier:
            self.consecutive += 1
            if self.consecutive >= self.persist_count:
                verdict = OutlierVerdict(False, True, verdict.score)
        else:
            self.consecutive = 0
        self.history.append(value)      # every valid value joins the history
        return verdict

    def _judge(self, value: float) -> OutlierVerdict:
        if len(self.history) < self.min_history:
            return OutlierVerdict(False)
        data = list(self.history)
        if self.method == "mad":
            median = statistics.median(data)
            mad = statistics.median(abs(x - median) for x in data)
            scale = max(MAD_TO_SIGMA * mad, self.min_scale)
            score = abs(value - median) / scale
            return OutlierVerdict(score > self.threshold, False, score)
        q1, _, q3 = statistics.quantiles(data, n=4)
        iqr = max(q3 - q1, self.min_scale)
        if value > q3:
            score = (value - q3) / iqr
        elif value < q1:
            score = (q1 - value) / iqr
        else:
            score = 0.0
        return OutlierVerdict(score > self.threshold, False, score)

    def dump_state(self) -> dict:
        return {"history": list(self.history), "consecutive": self.consecutive}

    def load_state(self, state: dict) -> None:
        self.history.clear()
        self.history.extend(state.get("history", []))
        self.consecutive = state.get("consecutive", 0)


class OutlierBank:
    """Independent detectors per (sensor_id, parameter)."""

    def __init__(self, **detector_kwargs):
        self.kwargs = detector_kwargs
        self._detectors: Dict[Tuple[str, str], RollingOutlierDetector] = {}

    def get(self, sensor_id: str, parameter: str) -> RollingOutlierDetector:
        key = (sensor_id, parameter)
        if key not in self._detectors:
            self._detectors[key] = RollingOutlierDetector(**self.kwargs)
        return self._detectors[key]

    def check(self, sensor_id: str, parameter: str, value: Optional[float]) -> OutlierVerdict:
        return self.get(sensor_id, parameter).check(value)

    def dump_all(self) -> Dict[Tuple[str, str], dict]:
        return {k: d.dump_state() for k, d in self._detectors.items()}

    def load(self, sensor_id: str, parameter: str, state: dict) -> None:
        self.get(sensor_id, parameter).load_state(state)