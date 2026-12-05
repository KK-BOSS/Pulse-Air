"""Overall AQI from already-averaged pollutant concentrations.

Rules implemented (CPCB National AQI):
  * every pollutant gets its own sub-index;
  * the overall AQI is the MAXIMUM valid sub-index, never an average;
  * a pollutant counts only if it has a valid concentration and (when the
    number of hours behind the average is given) at least its minimum hours;
  * the overall AQI is issued only if at least ``min_pollutants`` pollutants are
    valid and at least one of them is PM2.5 or PM10; otherwise the result is
    ``insufficient_data`` with NO AQI number (sub-indices are still reported);
  * missing pollutants are never replaced by zero.

Which pollutants exist comes from the breakpoint table, so adding SO2, O3, NH3
or Pb is a data change, not a code change.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional, Tuple, Union

from aqi.aqi_categories import categorize
from aqi.breakpoints import BreakpointTable, load_breakpoints
from aqi.sub_index import OK, SubIndexResult, calculate_sub_index

VALID = "valid"
INSUFFICIENT = "insufficient_data"
INSUFFICIENT_COVERAGE = "insufficient_coverage"

CPCB_FULL_SET = ("pm25", "pm10", "no2", "so2", "co", "o3", "nh3", "pb")
_EXTRA_LABELS = {"so2": "SO2", "o3": "O3", "nh3": "NH3", "pb": "Pb"}


@dataclass(frozen=True)
class PollutantReading:
    """An averaged concentration plus how many hours of data are behind it."""
    concentration: Optional[float]
    hours: Optional[float] = None      # None = coverage not checked here


@dataclass(frozen=True)
class AQIResult:
    status: str                                     # valid | insufficient_data
    aqi: Optional[int]
    category: Optional[str]
    dominant_pollutant: Optional[str]
    tied_pollutants: Tuple[str, ...]
    sub_indices: Dict[str, SubIndexResult]
    pollutants_used: Tuple[str, ...]
    pollutants_excluded: Dict[str, str]             # pollutant -> why it was left out
    cpcb_pollutants_not_measured: Tuple[str, ...]
    reasons: Tuple[str, ...] = field(default_factory=tuple)   # why insufficient
    notes: Tuple[str, ...] = field(default_factory=tuple)     # limitations of a valid result

    @property
    def is_valid(self) -> bool:
        return self.status == VALID

    def to_dict(self) -> dict:
        return {
            "status": self.status, "aqi": self.aqi, "category": self.category,
            "dominant_pollutant": self.dominant_pollutant,
            "tied_pollutants": list(self.tied_pollutants),
            "sub_indices": {
                k: {"status": s.status, "sub_index": s.sub_index, "category": s.category,
                    "concentration": s.concentration, "extrapolated": s.extrapolated,
                    "reason": s.reason}
                for k, s in self.sub_indices.items()},
            "pollutants_used": list(self.pollutants_used),
            "pollutants_excluded": dict(self.pollutants_excluded),
            "cpcb_pollutants_not_measured": list(self.cpcb_pollutants_not_measured),
            "reasons": list(self.reasons), "notes": list(self.notes),
        }


def _as_reading(item: Union[None, float, int, PollutantReading]) -> PollutantReading:
    return item if isinstance(item, PollutantReading) else PollutantReading(item)


def calculate_aqi(
    readings: Mapping[str, Union[None, float, int, PollutantReading]],
    table: Optional[BreakpointTable] = None,
    *,
    min_pollutants: int = 3,
    required_one_of: Tuple[str, ...] = ("pm25", "pm10"),
    full_set: Tuple[str, ...] = CPCB_FULL_SET,
) -> AQIResult:
    table = table or load_breakpoints()
    unknown = sorted(set(readings) - set(table.pollutants))
    if unknown:
        raise ValueError(f"no breakpoints configured for: {', '.join(unknown)}")

    sub_indices: Dict[str, SubIndexResult] = {}
    for key, spec in table.pollutants.items():
        reading = _as_reading(readings.get(key))
        if (reading.concentration is not None and reading.hours is not None
                and not reading.hours >= spec.min_hours):
            sub_indices[key] = SubIndexResult(
                key, INSUFFICIENT_COVERAGE,
                reason=f"only {reading.hours:g} of the {spec.min_hours} required hours of data")
        else:
            sub_indices[key] = calculate_sub_index(spec, reading.concentration)

    used = tuple(k for k, s in sub_indices.items() if s.status == OK)
    excluded = {k: (s.reason or s.status) for k, s in sub_indices.items() if s.status != OK}
    not_measured = tuple(k for k in full_set if k not in table.pollutants)

    reasons = []
    if len(used) < min_pollutants:
        reasons.append(f"only {len(used)} valid pollutant(s); at least {min_pollutants} are required")
    if required_one_of and not any(k in used for k in required_one_of):
        names = " or ".join(table.pollutants[k].label if k in table.pollutants else k
                            for k in required_one_of)
        reasons.append(f"{names} must be among the valid pollutants")

    if reasons:
        return AQIResult(INSUFFICIENT, None, None, None, (), sub_indices, used, excluded,
                         not_measured, tuple(reasons))

    top = max(sub_indices[k].sub_index for k in used)
    tied = tuple(k for k in used if sub_indices[k].sub_index == top)
    notes = []
    if not_measured:
        measured = ", ".join(table.pollutants[k].label for k in used)
        missing = ", ".join(_EXTRA_LABELS.get(k, k) for k in not_measured)
        notes.append(f"Calculated from {measured} only; {missing} not measured.")
    if any(sub_indices[k].extrapolated for k in used):
        notes.append("A concentration above the highest breakpoint was extrapolated and capped at 500.")
    if not table.verified:
        notes.append("Breakpoint table not yet verified against the official CPCB report.")
    return AQIResult(VALID, top, categorize(top, table).name, tied[0], tied, sub_indices,
                     used, excluded, not_measured, (), tuple(notes))
