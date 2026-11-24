"""Streaming outlier detection that only looks at PAST readings.

An outlier is flagged, never deleted: a real pollution spike is data, not
noise. If a "spike" persists for several readings in the SAME direction it is
re-labelled a level shift (a genuine change in the air). When that happens the
detector re-centres its window on the new level, so the new level is not
flagged again and again.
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
        if persist_count < 1:
            raise ValueError("persist_count must be >= 1")
        self.method = method
        self.threshold = threshold
        self.min_scale = min_scale
        self.min_history = min_history
        self.persist_count = persist_count
        self.history: Deque[float] = deque(maxlen=window)
        self.pending: List[float] = []     # current streak of one-sided outliers
        self.pending_side = 0              # +1 above the window, -1 below
        self.consecutive = 0               # kept for state compatibility

    def check(self, value: Optional[float]) -> OutlierVerdict:
        """Judge a value against the past window, then update the window."""
        if value is None:
            return OutlierVerdict(False)
        is_out, score, side = self._judge(value)

        if not is_out:
            self._flush_pending()          # an isolated spike never enters the window
            self.history.append(value)
            return OutlierVerdict(False, False, score)

        if side != self.pending_side:      # direction changed: a new streak starts
            self.pending, self.pending_side = [], side
        self.pending.append(value)
        self.consecutive = len(self.pending)

        if len(self.pending) >= self.persist_count:
            self._rebase()                 # the level really changed
            return OutlierVerdict(False, True, score)
        return OutlierVerdict(True, False, score)

    def _flush_pending(self) -> None:
        self.pending, self.pending_side, self.consecutive = [], 0, 0

    def _rebase(self) -> None:
        """Move the window to the new level.

        Air-quality noise usually grows with the level, so for positive data the
        window is rescaled by the ratio of the two levels (keeping its relative
        spread); otherwise it is simply shifted.
        """
        old = list(self.history)
        old_level = statistics.median(old)
        new_level = statistics.median(self.pending)
        self.history.clear()
        if old_level > 0 and new_level > 0:
            ratio = new_level / old_level
            self.history.extend(x * ratio for x in old)
        else:
            shift = new_level - old_level
            self.history.extend(x + shift for x in old)
        self.history.extend(self.pending)
        self._flush_pending()

    def _judge(self, value: float):
        if len(self.history) < self.min_history:
            return False, None, 0
        data = list(self.history)
        median = statistics.median(data)
        side = 1 if value >= median else -1
        if self.method == "mad":
            mad = statistics.median(abs(x - median) for x in data)
            scale = max(MAD_TO_SIGMA * mad, self.min_scale)
            score = abs(value - median) / scale
            return score > self.threshold, score, side
        q1, _, q3 = statistics.quantiles(data, n=4)
        iqr = max(q3 - q1, self.min_scale)
        if value > q3:
            score = (value - q3) / iqr
        elif value < q1:
            score = (q1 - value) / iqr
        else:
            score = 0.0
        return score > self.threshold, score, side

    def dump_state(self) -> dict:
        return {"history": list(self.history), "pending": list(self.pending),
                "pending_side": self.pending_side}

    def load_state(self, state: dict) -> None:
        self.history.clear()
        self.history.extend(state.get("history", []))
        self.pending = list(state.get("pending", []))
        self.pending_side = state.get("pending_side", 0)
        self.consecutive = len(self.pending)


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