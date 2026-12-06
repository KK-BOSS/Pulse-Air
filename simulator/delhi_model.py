"""Delhi-calibrated air-quality model for the Pulse Air simulator.

Everything produced here is SIMULATED. It is not real sensor data. The numbers are calibrated
on statistics measured from real CPCB station files (delhi_profile.json, built by
backend/scripts/profile_cpcb.py), so simulated sensors move like Delhi stations instead of
staying in the "good" range:

  baseline   the typical value for the month and hour of day (smoothly interpolated),
             in log space for pollutants, so winter smog and the monsoon are both reproduced;
  episodes   a slowly changing multiplicative deviation (hours to days) with the measured size
             and persistence; PM2.5, PM10, NO2 and CO share it, so they rise together;
  turbulence a fast, small variation (minutes);
  spikes     short local pollution spikes that decay within minutes.

The model has the same interface as SimulatedSensor in sensor_simulator.py:
``step(sim_time, dt)`` returns one reading; ``sim_time`` is India Standard Time.
"""
from __future__ import annotations

import calendar
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import simulation_config as cfg

IST_OFFSET = timedelta(hours=5, minutes=30)
POLLUTANTS = ("pm25", "pm10", "co", "no2")
PARAMS = POLLUTANTS + ("temperature", "humidity")
DEFAULT_PROFILE = Path(__file__).with_name("delhi_profile.json")

# How strongly each pollutant follows the shared "episode" factor (1 = identical).
COMMON_WEIGHT = {"pm25": 1.0, "pm10": 0.92, "no2": 0.6, "co": 0.6}
TEMP_HUMIDITY_LINK = -0.6        # warmer air tends to be drier

FAST_TAU_SECONDS = 600.0         # turbulence time scale
FAST_STD_LOG = 0.03              # ~3 % wiggle on pollutants
FAST_STD_TEMPERATURE = 0.10      # deg C
FAST_STD_HUMIDITY = 0.5          # % RH
SPIKE_TAU_SECONDS = 300.0
SPIKE_RATE_SCALE = 0.25          # profile.spikes_per_hour is a legacy value; Delhi stations spike less often

# PM2.5 labels used only in the simulator log (the CPCB PM2.5 breakpoints). Not an official AQI.
PM25_BANDS = ((30, "good"), (60, "satisfactory"), (90, "moderate"), (120, "poor"), (250, "very-poor"))


class ProfileError(RuntimeError):
    """The Delhi profile file is missing or unusable."""


class Station:
    """Baseline and variability of one CPCB station, read from the profile."""

    def __init__(self, code: str, data: dict):
        self.code = code
        self.cells = {p: {} for p in PARAMS}
        for p in PARAMS:
            for key, stats in data.get("month_hour", {}).get(p, {}).items():
                value = stats.get("log_mean") if p in POLLUTANTS else stats.get("mean")
                if value is not None:
                    self.cells[p][(int(key[:2]), int(key[3:]))] = value
            if not self.cells[p]:
                raise ProfileError(f"Station {code} has no data for {p}.")
        variability = data.get("variability", {})
        self.std, self.tau = {}, {}
        for p in PARAMS:
            entry = variability.get(p) or {}
            self.std[p] = float(entry.get("anomaly_std") or 0.5)
            rho = min(max(float(entry.get("anomaly_autocorr_lag1") or 0.85), 0.3), 0.98)
            self.tau[p] = -3600.0 / math.log(rho)      # decay time of an episode, seconds
        self._month_mean = {}

    def _cell(self, p: str, month: int, hour: int) -> float:
        value = self.cells[p].get((month, hour))
        if value is not None:
            return value
        key = (p, month)
        if key not in self._month_mean:
            same = [v for (m, _), v in self.cells[p].items() if m == month] or list(self.cells[p].values())
            self._month_mean[key] = sum(same) / len(same)
        return self._month_mean[key]

    def baseline(self, p: str, when: datetime) -> float:
        """Typical value (log for pollutants) at ``when``, interpolated across hours and months."""
        hour_float = when.hour + when.minute / 60 + when.second / 3600
        h0 = int(hour_float) % 24
        h1, frac = (h0 + 1) % 24, hour_float - int(hour_float)
        days = calendar.monthrange(when.year, when.month)[1]
        position = (when.day - 1 + hour_float / 24) / days            # 0..1 through the month
        if position < 0.5:
            other, weight = (when.month - 2) % 12 + 1, 0.5 - position  # blend with the previous month
        else:
            other, weight = when.month % 12 + 1, position - 0.5        # blend with the next month

        def at(month):
            return (1 - frac) * self._cell(p, month, h0) + frac * self._cell(p, month, h1)

        return (1 - weight) * at(when.month) + weight * at(other)


class DelhiProfile:
    def __init__(self, data: dict, path):
        self.path = path
        self.generated_at = data.get("generated_at")
        self.stations = {code: Station(code, d) for code, d in data.get("stations", {}).items()}
        if not self.stations:
            raise ProfileError(f"{path} contains no stations.")

    @classmethod
    def load(cls, path=None) -> "DelhiProfile":
        path = Path(path) if path else DEFAULT_PROFILE
        if not path.is_file():
            raise ProfileError(
                f"Delhi profile not found: {path}. Create it with: python scripts/profile_cpcb.py "
                "(run from the backend folder), or start the simulator with --model legacy."
            )
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")), path)
        except (ValueError, KeyError) as exc:
            raise ProfileError(f"Delhi profile {path} is not usable: {exc}") from exc

    def station(self, code: str) -> Station:
        if code not in self.stations:
            raise ProfileError(f"Station {code} is not in the profile (available: {', '.join(self.stations)}).")
        return self.stations[code]


def _ou(state: float, dt: float, tau: float, rng) -> float:
    """One step of a unit-variance Ornstein-Uhlenbeck process (exact for any dt)."""
    a = math.exp(-dt / tau)
    return state * a + math.sqrt(1.0 - a * a) * rng.gauss(0.0, 1.0)


class DelhiSensor:
    """One simulated sensor whose behaviour follows a real Delhi station's statistics."""

    def __init__(self, profile, rng, delhi: DelhiProfile, scenario="auto", start_time=None, month=None):
        if not getattr(profile, "station", ""):
            raise ProfileError(f"Sensor {profile.sensor_id} has no 'station' set in simulation_config.py.")
        self.profile = profile
        self.rng = rng
        self.station = delhi.station(profile.station)
        self.scenario = scenario
        self.month = month
        self.offset = cfg.DELHI_SCENARIO_OFFSET.get(scenario, 0.0)
        # start in the long-run distribution so the first readings are not a warm-up transient
        self.common = rng.gauss(0, 1)
        self.own = {p: rng.gauss(0, 1) for p in PARAMS}
        self.fast = {p: rng.gauss(0, 1) for p in PARAMS}
        self.spike = 0.0
        self.last_pm25 = None

    @property
    def regime(self) -> str:
        """Short label for the log: the current PM2.5 band (not an official AQI category)."""
        if self.last_pm25 is None:
            return "n/a"
        for limit, name in PM25_BANDS:
            if self.last_pm25 < limit:
                return name
        return "severe"

    def _clock(self, sim_time: datetime) -> datetime:
        if not self.month:
            return sim_time
        return sim_time.replace(month=self.month, day=min(sim_time.day, 28))

    def step(self, sim_time: datetime, dt: float) -> dict:
        rng, st = self.rng, self.station
        when = self._clock(sim_time)

        self.common = _ou(self.common, dt, st.tau["pm25"], rng)
        for p in PARAMS:
            self.own[p] = _ou(self.own[p], dt, st.tau[p], rng)
            self.fast[p] = _ou(self.fast[p], dt, FAST_TAU_SECONDS, rng)
        self.spike *= math.exp(-dt / SPIKE_TAU_SECONDS)
        if rng.random() < self.profile.spikes_per_hour * SPIKE_RATE_SCALE * dt / 3600.0:
            self.spike += math.log(1 + rng.uniform(0.3, 0.8))

        true = {}
        for p in POLLUTANTS:
            w = COMMON_WEIGHT[p]
            episode = w * self.common + math.sqrt(1 - w * w) * self.own[p]
            z = st.std[p] * episode + FAST_STD_LOG * self.fast[p] + self.offset
            if p in ("pm25", "pm10"):
                z += self.spike
            true[p] = math.exp(st.baseline(p, when) + z)
        true["temperature"] = (st.baseline("temperature", when) + st.std["temperature"] * self.own["temperature"]
                               + FAST_STD_TEMPERATURE * self.fast["temperature"])
        link = TEMP_HUMIDITY_LINK
        humidity_episode = link * self.own["temperature"] + math.sqrt(1 - link * link) * self.own["humidity"]
        true["humidity"] = (st.baseline("humidity", when) + st.std["humidity"] * humidity_episode
                            + FAST_STD_HUMIDITY * self.fast["humidity"])
        self.last_pm25 = true["pm25"]

        # What the sensor reports: the true state plus measurement noise.
        pm25 = true["pm25"] * (1 + rng.gauss(0, cfg.PM_MEASUREMENT_NOISE_REL))
        pm10 = true["pm10"] * (1 + rng.gauss(0, cfg.PM_MEASUREMENT_NOISE_REL))
        pm10 = max(pm10, pm25)                      # PM10 includes PM2.5, so it cannot be smaller
        reported = {
            "pm25": pm25, "pm10": pm10,
            "co": true["co"] + rng.gauss(0, cfg.CO_MEASUREMENT_NOISE),
            "no2": true["no2"] + rng.gauss(0, cfg.NO2_MEASUREMENT_NOISE),
            "temperature": true["temperature"] + rng.gauss(0, cfg.TEMP_MEASUREMENT_NOISE),
            "humidity": true["humidity"] + rng.gauss(0, cfg.HUMIDITY_MEASUREMENT_NOISE),
        }
        digits = {"pm25": 1, "pm10": 1, "co": 2, "no2": 1, "temperature": 1, "humidity": 1}
        out = {}
        for p, value in reported.items():
            lo, hi = cfg.SAFE_LIMITS[p]
            if p == "humidity":
                lo = 5.0                            # keep a realistic floor
            out[p] = round(min(max(value, lo), hi), digits[p])
        return out
