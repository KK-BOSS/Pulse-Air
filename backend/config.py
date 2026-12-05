"""Application configuration, loaded from environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _hourly_kalman(sigmas):
    """Kalman (q_per_second, r) per parameter for HOURLY data.

    sigma = typical size of a one-hour change, measured from the CPCB station files as the
    robust (MAD-based) spread of consecutive-hour differences, averaged over the three stations.
    q_per_second = sigma^2 / 3600 (the filter multiplies by the seconds between readings).
    r = 0.25 * sigma^2: station values are already hourly averages, so measurement noise is
    kept smaller than real hour-to-hour change. The filter then smooths lightly (steady-state
    gain about 0.83) and does not flatten genuine pollution episodes. ASSUMPTION to re-evaluate.
    """
    return {name: (sigma ** 2 / 3600.0, 0.25 * sigma ** 2) for name, sigma in sigmas.items()}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")

    # SQLite by default. Switching to PostgreSQL later only needs a new DATABASE_URL.
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'pulse_air.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]

    DEBUG = os.getenv("FLASK_DEBUG", "0") == "1"
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))
    
    # --- Ingestion validation (Task 2) ---
    # Default accepted range (min, max) for each measurement. A sensor can override
    # these through its own `measurement_limits` column.
    MEASUREMENT_LIMITS = {
        "pm25": (0, 1000),         # ug/m3
        "pm10": (0, 2000),         # ug/m3
        "co": (0, 100),            # mg/m3
        "no2": (0, 2000),          # ug/m3
        "temperature": (-40, 85),  # deg C
        "humidity": (0, 100),      # %
    }
    # Readings stamped further in the future than this are rejected (clock errors).
    MAX_FUTURE_SKEW_SECONDS = 300
    
    # --- Read APIs (Task 2) ---
    DEFAULT_PAGE_SIZE = 50
    MAX_PAGE_SIZE = 500
    # A sensor counts as online if the server received data from it this recently...
    ONLINE_WITHIN_SECONDS = 60
    # ...as delayed up to this long ago, and as offline beyond that.
    DELAYED_WITHIN_SECONDS = 300

    # --- Task 3: preprocessing ---
    PREPROCESSING_BATCH_SIZE = 1000
    PREPROCESSING_MAX_GAP_SECONDS = 300
    PREPROCESSING_MAX_CONSECUTIVE_PREDICTIONS = 6
    PREPROCESSING_OUTLIER_METHOD = "mad"        # "mad" or "iqr"
    PREPROCESSING_OUTLIER_WINDOW = 60
    PREPROCESSING_OUTLIER_MIN_HISTORY = 15
    PREPROCESSING_OUTLIER_THRESHOLD = 5.0
    PREPROCESSING_OUTLIER_PERSIST = 3
    PREPROCESSING_OUTLIER_R_SCALE = 10.0
    PREPROCESSING_LEVEL_SHIFT_BOOST = 10.0

    # --- Task 3B: archived CPCB stations (one reading per hour) ---
    # Settings that differ from the simulator's (readings every few seconds). Time limits are
    # in seconds. A gap of up to 3 h is bridged by prediction; a longer silence restarts the filter.
    PREPROCESSING_BY_SOURCE = {
        "cpcb_historical": {
            "max_gap_seconds": 3 * 3600,
            "max_consecutive_predictions": 3,
            "outlier_window": 72,           # hours of history used by the outlier detector
            "outlier_min_history": 24,
            "outlier_persist": 3,
            "kalman_params": _hourly_kalman({
                "pm25": 13.0, "pm10": 30.0, "co": 0.18, "no2": 6.5,
                "temperature": 0.6, "humidity": 2.7,
            }),
            # CPCB analysers cap PM near 998-1000 ug/m3; such a value is not a real measurement.
            "saturation_limits": {"pm25": 990.0, "pm10": 990.0},
        },
    }

    AQI_BATCH_SIZE = 2000
    AQI_MIN_READINGS_PER_HOUR = 6
    # An archive station gives exactly one hourly average per clock hour.
    AQI_MIN_READINGS_PER_HOUR_BY_SOURCE = {"cpcb_historical": 1}
