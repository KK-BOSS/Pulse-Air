"""Rolling hourly averages for the CPCB AQI (past data only).

CPCB defines the AQI on averages of hourly values: 24 hours for PM2.5, PM10 and
NO2, 8 hours for CO (window lengths come from the breakpoint table). This
class turns a stream of readings into those averages:

  * readings are grouped into clock hours;
  * an hour counts only if it has at least ``min_readings_per_hour`` readings of
    that pollutant (so one stray reading is not an "hour of data");
  * the window average is the mean of the hourly means, each hour weighted
    equally, and ``hours`` is how many hours were available;
  * only readings already added are used, so there is no look-ahead.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Mapping, Optional

from aqi.aqi_calculator import PollutantReading
from aqi.breakpoints import BreakpointTable, load_breakpoints


class RollingHourlyAverager:
    def __init__(self, table: Optional[BreakpointTable] = None, min_readings_per_hour: int = 6):
        if min_readings_per_hour < 1:
            raise ValueError("min_readings_per_hour must be >= 1")
        self.table = table or load_breakpoints()
        self.min_readings = min_readings_per_hour
        self._buckets: Dict[datetime, Dict[str, List[float]]] = {}   # hour -> {pollutant: [sum, n]}
        self._last: Optional[datetime] = None
        self._longest = max(s.averaging_hours for s in self.table.pollutants.values())

    def add(self, timestamp: datetime, values: Mapping[str, Optional[float]]) -> None:
        """Add one reading's usable values. Must be called in time order."""
        if self._last is not None and timestamp < self._last:
            raise ValueError("readings must be added in time order")
        self._last = timestamp
        hour = timestamp.replace(minute=0, second=0, microsecond=0)
        bucket = self._buckets.setdefault(hour, {})
        for key, value in values.items():
            if value is None or key not in self.table.pollutants:
                continue
            cell = bucket.setdefault(key, [0.0, 0])
            cell[0] += value
            cell[1] += 1
        cutoff = timestamp - timedelta(hours=self._longest)
        for old in [h for h in self._buckets if h <= cutoff]:
            del self._buckets[old]

    def snapshot(self, timestamp: datetime) -> Dict[str, PollutantReading]:
        """Window averages (and hours of data behind them) as of ``timestamp``."""
        if self._last is not None and timestamp < self._last:
            raise ValueError("cannot look at a time earlier than the last reading added")
        result: Dict[str, PollutantReading] = {}
        for key, spec in self.table.pollutants.items():
            earliest = timestamp - timedelta(hours=spec.averaging_hours)
            means = []
            for hour, bucket in self._buckets.items():
                if hour <= earliest:
                    continue
                total, count = bucket.get(key, (0.0, 0))
                if count >= self.min_readings:
                    means.append(total / count)
            average = sum(means) / len(means) if means else None
            result[key] = PollutantReading(average, hours=len(means))
        return result