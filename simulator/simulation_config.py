"""Configuration for the Pulse Air sensor simulator.

Everything this simulator produces is SIMULATED data. It is never real sensor
data, and every simulated sensor ID starts with "SIM" so nothing downstream can
mistake it for hardware.
"""
from dataclasses import dataclass

# --------------------------------------------------------------------------
# Connection and timing
# --------------------------------------------------------------------------
DEFAULT_API_BASE_URL = "http://127.0.0.1:5000/api"
INTERVAL_PRESETS = (5, 10, 30)       # seconds between readings of one sensor
DEFAULT_INTERVAL_SECONDS = 5
MIN_SEND_INTERVAL_SECONDS = 1.0      # real seconds between two readings of one sensor
REQUEST_TIMEOUT_SECONDS = 10
MAX_RETRIES = 2                      # extra attempts after a network failure
RETRY_BACKOFF_SECONDS = 1.0
STARTUP_WAIT_SECONDS = 30            # how long to wait for the backend at startup

# --------------------------------------------------------------------------
# Air-quality conditions (simulation scenarios, NOT official AQI categories)
# --------------------------------------------------------------------------
REGIMES = ("normal", "moderate", "poor")

# Average length of an episode of each condition, in simulated minutes.
MEAN_EPISODE_MINUTES = {"normal": 25.0, "moderate": 12.0, "poor": 6.0}

# When an episode ends, which condition follows (condition, probability weight).
REGIME_TRANSITIONS = {
    "normal": (("moderate", 0.8), ("poor", 0.2)),
    "moderate": (("normal", 0.5), ("poor", 0.5)),
    "poor": (("moderate", 0.85), ("normal", 0.15)),
}

# Condition a sensor starts in when the scenario is "auto".
START_REGIME_WEIGHTS = (("normal", 0.70), ("moderate", 0.25), ("poor", 0.05))

# --------------------------------------------------------------------------
# Delhi model (default). Calibrated on real CPCB station files; see delhi_model.py
# --------------------------------------------------------------------------
DEFAULT_MODEL = "delhi"                  # "delhi" or "legacy" (the original 3-condition model)
# --scenario shifts the shared pollution episode (log scale): "normal" = cleaner than typical for
# the month, "moderate" = typical, "poor" = a heavy episode (about 2.2 times the typical PM level).
DELHI_SCENARIO_OFFSET = {"auto": 0.0, "normal": -0.6, "moderate": 0.0, "poor": 0.8}

# --------------------------------------------------------------------------
# Dynamics: how quickly each quantity moves toward its target (seconds)
# --------------------------------------------------------------------------
PM_RELAX_SECONDS = 120.0
GAS_RELAX_SECONDS = 180.0
WEATHER_RELAX_SECONDS = 900.0
PROCESS_NOISE_REL = 0.02       # small random wobble of the true PM2.5 level
PM_RATIO_MEAN = 1.7            # typical PM10 / PM2.5 ratio

# Weather (adjust to the season you want to imitate)
TEMP_MEAN_C = 22.0
TEMP_AMPLITUDE_C = 7.0         # half of the day/night swing

# --------------------------------------------------------------------------
# Sensor measurement noise (added on top of the true state)
# --------------------------------------------------------------------------
PM_MEASUREMENT_NOISE_REL = 0.04     # 4 % of the value
CO_MEASUREMENT_NOISE = 0.03         # mg/m3
NO2_MEASUREMENT_NOISE = 1.5         # ug/m3
TEMP_MEASUREMENT_NOISE = 0.3        # deg C
HUMIDITY_MEASUREMENT_NOISE = 1.5    # % RH

# Generated values are clamped inside these limits so they always pass the
# backend's default validation ranges.
SAFE_LIMITS = {
    "pm25": (0.0, 990.0),         # ug/m3
    "pm10": (0.0, 1990.0),        # ug/m3
    "co": (0.0, 99.0),            # mg/m3
    "no2": (0.0, 1990.0),         # ug/m3
    "temperature": (-39.0, 84.0), # deg C
    "humidity": (0.0, 100.0),     # %
}


EMPTY_SENSOR_ID = "SIM-EMPTY"
EMPTY_SENSOR_LOCATION = "Simulated - Empty (no readings)"

# --------------------------------------------------------------------------
# Sensor profiles
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class SensorProfile:
    sensor_id: str
    location: str
    pm25_levels: dict        # typical PM2.5 (ug/m3) in each condition
    rush_gain: float         # extra PM2.5 at the peak of rush hour
    co_base: float           # mg/m3
    co_traffic: float        # extra CO at rush hour
    no2_base: float          # ug/m3
    no2_traffic: float       # extra NO2 at rush hour
    temp_offset: float       # deg C relative to TEMP_MEAN_C
    humidity_offset: float   # % relative to the typical value
    spikes_per_hour: float   # average number of short pollution spikes per hour
    station: str = ""        # CPCB station whose statistics the Delhi model copies (site id)

    @classmethod
    def empty(cls):
        """The registered-but-silent sensor: it exists on the dashboard but never sends readings."""
        return cls(sensor_id=EMPTY_SENSOR_ID, location=EMPTY_SENSOR_LOCATION, pm25_levels={},
                   rush_gain=0.0, co_base=0.0, co_traffic=0.0, no2_base=0.0, no2_traffic=0.0,
                   temp_offset=0.0, humidity_offset=0.0, spikes_per_hour=0.0)


SENSOR_PROFILES = (
    SensorProfile(
        sensor_id="SIM-001",
        location="Simulated - Roadside",
        pm25_levels={"normal": 45.0, "moderate": 95.0, "poor": 170.0},
        rush_gain=25.0, co_base=0.6, co_traffic=1.2,
        no2_base=35.0, no2_traffic=40.0,
        temp_offset=1.0, humidity_offset=-2.0, spikes_per_hour=3.0,
        station="301",     # roadside -> Anand Vihar
    ),
    SensorProfile(
        sensor_id="SIM-002",
        location="Simulated - Residential Garden",
        pm25_levels={"normal": 20.0, "moderate": 55.0, "poor": 110.0},
        rush_gain=8.0, co_base=0.35, co_traffic=0.3,
        no2_base=15.0, no2_traffic=12.0,
        temp_offset=-1.0, humidity_offset=4.0, spikes_per_hour=1.0,
        station="5393",    # residential -> Chandni Chowk (lowest levels of the three)
    ),
    SensorProfile(
        sensor_id="SIM-003",
        location="Simulated - Industrial Edge",
        pm25_levels={"normal": 55.0, "moderate": 115.0, "poor": 200.0},
        rush_gain=12.0, co_base=0.8, co_traffic=0.5,
        no2_base=45.0, no2_traffic=20.0,
        temp_offset=1.5, humidity_offset=-3.0, spikes_per_hour=4.0,
        station="1420",    # industrial edge -> Ashok Vihar
    ),
)
