"""Pollutant sub-index: CPCB linear interpolation between breakpoints.

    Ip = (IHI - ILO) / (BHI - BLO) * (Cp - BLO) + ILO

A missing concentration is reported as ``missing`` and an impossible one
(negative, NaN, infinite, not a number) as ``invalid``. Neither is ever turned
into zero, and neither yields a sub-index.

The concentration is first rounded (half-up) to the pollutant's precision so it
always falls inside a printed band. A value on a shared band edge belongs to
the lower band.

Open-ended top band (e.g. PM2.5 "250+"): the table has no upper breakpoint, so
the band is treated as having the same width as the band below it and the
result is capped at 500. The result is marked ``extrapolated``. This is an
assumption until it is confirmed against the official CPCB document.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Optional

from aqi.breakpoints import Band, PollutantSpec

AQI_MAX = 500

OK = "ok"
MISSING = "missing"
INVALID = "invalid"


@dataclass(frozen=True)
class SubIndexResult:
    pollutant: str
    status: str                       # ok | missing | invalid
    concentration: Optional[float] = None   # the rounded value actually used
    sub_index: Optional[int] = None
    category: Optional[str] = None
    extrapolated: bool = False        # True when it fell in the open-ended top band
    reason: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.status == OK


def round_concentration(value: float, precision: int) -> float:
    """Round half-up (30.5 -> 31), not banker's rounding."""
    quantum = Decimal(1).scaleb(-precision)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _round_half_up(fraction: Fraction) -> int:
    return math.floor(fraction + Fraction(1, 2))


def _find_band(spec: PollutantSpec, c: float) -> int:
    """Index of the first band whose upper limit is >= c (last band is open)."""
    for idx, band in enumerate(spec.bands):
        if band.c_high is None or c <= band.c_high:
            return idx
    return len(spec.bands) - 1


def _interpolate(band: Band, c_high: float, c: float) -> Fraction:
    c_lo, c_hi = Fraction(str(band.c_low)), Fraction(str(c_high))
    return Fraction(band.i_high - band.i_low) / (c_hi - c_lo) * (Fraction(str(c)) - c_lo) + band.i_low


def calculate_sub_index(spec: PollutantSpec, concentration) -> SubIndexResult:
    """Sub-index for one pollutant from an (already averaged) concentration."""
    key = spec.key
    if concentration is None:
        return SubIndexResult(key, MISSING, reason="no measurement")
    if isinstance(concentration, bool) or not isinstance(concentration, (int, float)):
        return SubIndexResult(key, INVALID, reason="not a number")
    if math.isnan(concentration) or math.isinf(concentration):
        return SubIndexResult(key, INVALID, reason="not a finite number")
    if concentration < 0:
        return SubIndexResult(key, INVALID, reason="negative concentration")

    c = round_concentration(float(concentration), spec.precision)
    idx = _find_band(spec, c)
    band = spec.bands[idx]
    extrapolated = band.c_high is None
    if extrapolated:
        below = spec.bands[idx - 1]
        c_high = band.c_low + (below.c_high - below.c_low)   # same width as the band below
    else:
        c_high = band.c_high

    sub = _round_half_up(_interpolate(band, c_high, c))
    sub = max(0, min(AQI_MAX, sub))
    return SubIndexResult(key, OK, concentration=c, sub_index=sub,
                          category=band.category, extrapolated=extrapolated)