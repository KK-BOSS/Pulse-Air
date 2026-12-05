"""CPCB AQI breakpoint tables, loaded from a data file and validated.

The numbers live in ``aqi/data/cpcb_breakpoints.json`` (not in code) so a
correction never touches the calculation logic, and so the table can carry
its own source and "verified" status. Adding a pollutant (SO2, O3, NH3, Pb)
means adding an entry to that file.

Table conventions (as printed by CPCB):
  * concentration bands may leave a one-step gap (PM2.5 30 -> 31): the input
    concentration is rounded to the pollutant's ``precision`` first, so every
    rounded value lands in a band;
  * bands may share an edge value (CO 10 and 17): a value on a shared edge
    belongs to the LOWER band (first band whose upper limit is >= value);
  * the last band is open-ended (upper limit null).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_PATH = Path(__file__).parent / "data" / "cpcb_breakpoints.json"


class BreakpointError(ValueError):
    """The breakpoint table is malformed."""


@dataclass(frozen=True)
class Category:
    name: str
    aqi_low: int
    aqi_high: int


@dataclass(frozen=True)
class Band:
    c_low: float
    c_high: Optional[float]      # None = open-ended top band
    i_low: int
    i_high: int
    category: str


@dataclass(frozen=True)
class PollutantSpec:
    key: str
    label: str
    unit: str
    averaging_hours: int
    min_hours: int
    precision: int               # decimals kept when rounding a concentration
    bands: Tuple[Band, ...]


@dataclass(frozen=True)
class BreakpointTable:
    source: dict
    categories: Tuple[Category, ...]
    pollutants: Dict[str, PollutantSpec]

    @property
    def verified(self) -> bool:
        return bool(self.source.get("verified"))

    def spec(self, key: str) -> PollutantSpec:
        try:
            return self.pollutants[key]
        except KeyError:
            raise KeyError(f"no breakpoints configured for pollutant '{key}'") from None


def _build_categories(raw: list) -> Tuple[Category, ...]:
    cats = tuple(Category(c["name"], int(c["aqi_low"]), int(c["aqi_high"])) for c in raw)
    if not cats:
        raise BreakpointError("no AQI categories defined")
    if cats[0].aqi_low != 0:
        raise BreakpointError("first AQI category must start at 0")
    for prev, cur in zip(cats, cats[1:]):
        if cur.aqi_low != prev.aqi_high + 1:
            raise BreakpointError(f"AQI categories not contiguous at '{cur.name}'")
    for c in cats:
        if c.aqi_high < c.aqi_low:
            raise BreakpointError(f"category '{c.name}' has high < low")
    return cats


def _build_pollutant(key: str, raw: dict, cats: Tuple[Category, ...]) -> PollutantSpec:
    for field in ("label", "unit", "averaging_hours", "min_hours", "precision", "bands"):
        if field not in raw:
            raise BreakpointError(f"{key}: missing field '{field}'")
    precision = int(raw["precision"])
    step = round(10 ** -precision, 9)
    raw_bands = raw["bands"]
    if len(raw_bands) != len(cats):
        raise BreakpointError(f"{key}: needs one band per category ({len(cats)})")
    if not 1 <= int(raw["min_hours"]) <= int(raw["averaging_hours"]):
        raise BreakpointError(f"{key}: min_hours must be between 1 and averaging_hours")

    bands: List[Band] = []
    for idx, (pair, cat) in enumerate(zip(raw_bands, cats)):
        if len(pair) != 2:
            raise BreakpointError(f"{key}: band {idx} must be [low, high]")
        low, high = pair
        last = idx == len(raw_bands) - 1
        if low is None or (high is None and not last):
            raise BreakpointError(f"{key}: only the last band may be open-ended")
        if high is not None and high < low:
            raise BreakpointError(f"{key}: band {idx} has high < low")
        if idx > 0:
            prev_high = raw_bands[idx - 1][1]
            gap = round(low - prev_high, 9)
            if gap not in (0, step):
                raise BreakpointError(
                    f"{key}: band {idx} starts at {low} but previous band ends at {prev_high} "
                    f"(allowed: shared edge or a gap of exactly {step})")
        bands.append(Band(float(low), None if high is None else float(high),
                          cat.aqi_low, cat.aqi_high, cat.name))
    if raw_bands[0][0] != 0:
        raise BreakpointError(f"{key}: first band must start at 0")
    return PollutantSpec(key, raw["label"], raw["unit"], int(raw["averaging_hours"]),
                         int(raw["min_hours"]), precision, tuple(bands))


def parse_breakpoints(data: dict) -> BreakpointTable:
    """Validate a decoded JSON document and turn it into a BreakpointTable."""
    for field in ("source", "categories", "pollutants"):
        if field not in data:
            raise BreakpointError(f"missing top-level field '{field}'")
    cats = _build_categories(data["categories"])
    pollutants = {k: _build_pollutant(k, v, cats) for k, v in data["pollutants"].items()}
    if not pollutants:
        raise BreakpointError("no pollutants defined")
    return BreakpointTable(data["source"], cats, pollutants)


@lru_cache(maxsize=4)
def _load_cached(path: str) -> BreakpointTable:
    with open(path, encoding="utf-8") as handle:
        return parse_breakpoints(json.load(handle))


def load_breakpoints(path: Optional[Path] = None) -> BreakpointTable:
    """Load (and cache) the breakpoint table; raises BreakpointError if malformed."""
    return _load_cached(str(path or DEFAULT_PATH))
