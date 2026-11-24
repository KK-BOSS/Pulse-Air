"""ReadingProcessor: the whole preprocessing chain, still with no database.

For each reading of ONE sensor, and each parameter:

    raw value -> clean_value -> outlier check -> missing-value policy
              -> Kalman filter -> filtered value + flags

The raw values are copied into the result untouched.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from .data_quality import (
    GAP_RESET, IMPUTED, LEVEL_SHIFT, OUTLIER, RawPoint, TimestampIssue,
    clean_value, order_and_check, reading_status,
)
from .kalman_filter import DEFAULT_PARAMS, KalmanBank
from .missing_value_handler import PREDICT, USE, MissingValueHandler
from .outlier_detection import OutlierBank


@dataclass
class ProcessedPoint:
    reading_id: str
    timestamp: datetime
    raw: Dict[str, Optional[float]]        # exactly what arrived
    filtered: Dict[str, Optional[float]]   # Kalman estimate (None if unavailable)
    flags: Dict[str, List[str]]
    status: str


class ReadingProcessor:
    def __init__(self, parameters: Optional[Sequence[str]] = None,
                 kalman_params: Optional[Dict[str, Tuple[float, float]]] = None,
                 max_gap_seconds: float = 300.0,
                 max_consecutive_predictions: int = 6,
                 outlier_r_scale: float = 10.0,
                 level_shift_boost: float = 10.0,
                 outlier_kwargs: Optional[dict] = None):
        self.kalman_params = dict(kalman_params or DEFAULT_PARAMS)
        self.parameters = list(parameters or self.kalman_params.keys())
        self.max_gap_seconds = max_gap_seconds
        self.outlier_r_scale = outlier_r_scale
        self.level_shift_boost = level_shift_boost
        self.kalman = KalmanBank(self.kalman_params, max_gap_seconds)
        self.outliers = OutlierBank(**(outlier_kwargs or {}))
        self.missing = MissingValueHandler(max_consecutive_predictions)

    # ---- one reading ----
    def process_point(self, sensor_id: str, point: RawPoint) -> ProcessedPoint:
        filtered: Dict[str, Optional[float]] = {}
        flags: Dict[str, List[str]] = {}

        for parameter in self.parameters:
            raw_value = point.values.get(parameter)
            value, problem = clean_value(raw_value)
            param_flags: List[str] = [problem] if problem else []
            kfilter = self.kalman.get(sensor_id, parameter)
            had_state = kfilter.last_timestamp is not None

            decision = self.missing.decide(sensor_id, parameter, value)

            if decision.action == USE:
                verdict = self.outliers.check(sensor_id, parameter, value)
                r_scale = 1.0
                if verdict.is_outlier:
                    param_flags.append(OUTLIER)
                    r_scale = self.outlier_r_scale       # trust it less, keep it
                elif verdict.level_shift:
                    param_flags.append(LEVEL_SHIFT)
                    # the old estimate is stale: let the filter jump to the new level
                    kfilter.inflate(self.level_shift_boost * kfilter.r)
                result = kfilter.step(point.timestamp, value, r_scale=r_scale)
                if result.reset and had_state:
                    param_flags.append(GAP_RESET)
                filtered[parameter] = result.estimate
            elif decision.action == PREDICT:
                result = kfilter.step(point.timestamp, None)
                filtered[parameter] = result.estimate
                if result.estimate is not None:
                    param_flags.append(IMPUTED)
            else:                                        # SKIP: gap too long
                filtered[parameter] = None

            flags[parameter] = param_flags

        return ProcessedPoint(
            reading_id=point.reading_id,
            timestamp=point.timestamp,
            raw={p: point.values.get(p) for p in self.parameters},
            filtered=filtered,
            flags=flags,
            status=reading_status(flags, len(self.parameters)),
        )

    # ---- a batch for one sensor ----
    def process_batch(self, sensor_id: str, points: Sequence[RawPoint]
                      ) -> Tuple[List[ProcessedPoint], List[TimestampIssue]]:
        ordered, issues = order_and_check(points, self.max_gap_seconds)
        return [self.process_point(sensor_id, p) for p in ordered], issues

    # ---- persistence hooks for the service (Step 4) ----
    def dump_state(self) -> dict:
        return {
            "kalman": self.kalman.dump_all(),
            "outliers": self.outliers.dump_all(),
            "missing": self.missing.dump_state(),
        }

    def load_state(self, state: dict) -> None:
        for (sid, par), st in state.get("kalman", {}).items():
            self.kalman.load(sid, par, st)
        for (sid, par), st in state.get("outliers", {}).items():
            self.outliers.load(sid, par, st)
        self.missing.load_state(state.get("missing", {}))