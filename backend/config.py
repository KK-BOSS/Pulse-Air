"""Application configuration, loaded from environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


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