"""Data-quality helpers: flags, value checks, timestamp checks, status.

Nothing here changes a measurement. It only describes what is wrong with it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

# ---- per-value flags -------------------------------------------------------
MISSING = "missing"            # no value supplied
INVALID = "invalid"            # not a finite number (NaN, inf, text)
OUTLIER = "outlier"            # statistically unusual - kept, not deleted
LEVEL_SHIFT = "level_shift"    # unusual but persistent: treated as a real change
IMPUTED = "imputed"            # filtered value is a Kalman prediction, not a measurement
GAP_RESET = "gap_reset"        # filter restarted after a long silence

# ---- per-reading statuses (worst wins) -------------------------------------
GOOD, SUSPECT, DEGRADED, POOR = "good", "suspect", "degraded", "poor"


@dataclass
class RawPoint:
    """One raw reading, reduced to what preprocessing needs."""
    reading_id: str
    timestamp: datetime
    values: Dict[str, Optional[float]]


@dataclass
class TimestampIssue:
    reading_id: str
    kind: str              # "duplicate_timestamp" | "gap_before"
    detail: float = 0.0    # gap length in seconds for gap_before


def clean_value(value) -> Tuple[Optional[float], Optional[str]]:
    """Return (usable_value, flag). A bad value becomes None plus a flag."""
    if value is None:
        return None, MISSING
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, INVALID
    if not math.isfinite(value):
        return None, INVALID
    return float(value), None


def order_and_check(points: Sequence[RawPoint], max_gap_seconds: float
                    ) -> Tuple[List[RawPoint], List[TimestampIssue]]:
    """Sort one sensor's readings by time and report timestamp problems.

    * Duplicate timestamps: the first reading is kept, later ones are dropped
      from the filter stream (the raw rows themselves stay in the database).
    * A gap longer than max_gap_seconds is reported as gap_before.
    """
    ordered = sorted(points, key=lambda p: (p.timestamp, p.reading_id))
    kept: List[RawPoint] = []
    issues: List[TimestampIssue] = []
    for point in ordered:
        if kept and point.timestamp == kept[-1].timestamp:
            issues.append(TimestampIssue(point.reading_id, "duplicate_timestamp"))
            continue
        if kept:
            gap = (point.timestamp - kept[-1].timestamp).total_seconds()
            if gap > max_gap_seconds:
                issues.append(TimestampIssue(point.reading_id, "gap_before", gap))
        kept.append(point)
    return kept, issues


def reading_status(flags_by_parameter: Dict[str, List[str]], n_parameters: int) -> str:
    """Summarise a reading's flags into one status.

    poor      half or more of the parameters have no real measurement
    degraded  some value is missing/invalid/imputed, or the filter restarted
    suspect   some value is a suspected outlier (kept as measured)
    good      nothing to report
    """
    all_flags = [f for flags in flags_by_parameter.values() for f in flags]
    no_measurement = sum(
        1 for flags in flags_by_parameter.values()
        if MISSING in flags or INVALID in flags
    )
    if n_parameters and no_measurement * 2 >= n_parameters:
        return POOR
    if any(f in (MISSING, INVALID, IMPUTED, GAP_RESET) for f in all_flags):
        return DEGRADED
    if any(f in (OUTLIER, LEVEL_SHIFT) for f in all_flags):
        return SUSPECT
    return GOOD