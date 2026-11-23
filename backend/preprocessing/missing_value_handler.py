"""Missing-value policy: never invent data, never fill with zero.

For a missing value the Kalman filter can PREDICT from past readings. That is
honest for a short hole, but a long run of predictions is a guess about a
guess. So after `max_consecutive_predictions` in a row we stop and leave the
filtered value empty (None) until a real measurement returns.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

USE = "use"          # real measurement available
PREDICT = "predict"  # missing, but within the allowed short gap
SKIP = "skip"        # missing for too long: leave filtered value empty


@dataclass
class MissingDecision:
    action: str
    consecutive_missing: int


class MissingValueHandler:
    def __init__(self, max_consecutive_predictions: int = 6):
        if max_consecutive_predictions < 0:
            raise ValueError("max_consecutive_predictions must be >= 0")
        self.max_predictions = max_consecutive_predictions
        self._missing_run: Dict[Tuple[str, str], int] = {}

    def decide(self, sensor_id: str, parameter: str, value: Optional[float]) -> MissingDecision:
        key = (sensor_id, parameter)
        if value is not None:
            self._missing_run[key] = 0
            return MissingDecision(USE, 0)
        run = self._missing_run.get(key, 0) + 1
        self._missing_run[key] = run
        action = PREDICT if run <= self.max_predictions else SKIP
        return MissingDecision(action, run)

    def dump_state(self) -> Dict[Tuple[str, str], int]:
        return dict(self._missing_run)

    def load_state(self, state: Dict[Tuple[str, str], int]) -> None:
        self._missing_run = dict(state)
        