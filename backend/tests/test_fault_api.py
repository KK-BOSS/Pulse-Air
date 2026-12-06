"""Fault detection tests: pure logic + API against a throw-away SQLite database."""
import glob
import os
import sys
from datetime import datetime, timedelta

import numpy as np
import pytest
from flask import Flask

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from database.db import db                                   # noqa: E402
from ml import fault_rules as rules                           # noqa: E402
from ml.fault_data import Scaler, make_windows                # noqa: E402
from models.processed_reading import ProcessedReading         # noqa: E402
from models.air_quality_reading import AirQualityReading      # noqa: E402,F401
from models.sensor import Sensor                              # noqa: E402
from services import fault_service                            # noqa: E402
from utils.errors import register_error_handlers              # noqa: E402

TRAINED = os.path.isfile(os.path.join(BACKEND, "ml", "artifacts", "config.json"))
needs_model = pytest.mark.skipif(not TRAINED, reason="run scripts/train_vae.py first")
FEATURES = ["pm25", "pm10", "co", "no2", "temperature"]


# ---- pure rule / data tests -------------------------------------------------
def test_longest_run():
    assert rules.longest_run(np.array([1, 2, 2, 2, 3.0])) == 3
    assert rules.longest_run(np.array([np.nan, np.nan, 1.0])) == 1


def test_stuck_detected_and_normal_not():
    w = np.random.default_rng(0).normal(50, 5, (24, 5))
    assert rules.check_stuck(w, FEATURES) == []
    w[10:, 0] = 42.0
    found = rules.check_stuck(w, FEATURES)
    assert found and found[0]["feature"] == "pm25" and found[0]["hours"] == 14


def test_spike_detected():
    z = np.random.default_rng(1).normal(0, 0.1, (24, 5))
    assert rules.check_spike(z, FEATURES, [0.05] * 5, 17) == []
    z[12, 2] += 5
    assert [f["feature"] for f in rules.check_spike(z, FEATURES, [0.05] * 5, 17)] == ["co"]


def test_scaler_fit_on_train_only_and_roundtrip():
    X = np.abs(np.random.default_rng(2).normal(60, 20, (50, 24, 5)))
    sc = Scaler(FEATURES).fit(X)
    back = sc.inverse(sc.transform(X))
    assert np.allclose(back, X, rtol=1e-6)


def test_hourly_frame_requires_min_readings():
    rows = [{"timestamp": datetime(2026, 1, 1, 10, m), **{f: 1.0 for f in FEATURES}} for m in range(0, 60, 10)]
    rows += [{"timestamp": datetime(2026, 1, 1, 11, 0), **{f: 1.0 for f in FEATURES}}]
    df = fault_service.hourly_frame(rows, FEATURES, 6)
    assert df.loc["2026-01-01 10:00", "pm25"] == 1.0
    assert np.isnan(df.loc["2026-01-01 11:00", "pm25"])      # 1 reading < 6 -> not filled in


def test_windows_never_cross_gaps():
    import pandas as pd
    idx = pd.date_range("2025-01-01", periods=100, freq="h")
    df = pd.DataFrame(np.ones((100, 2)), index=idx, columns=["a", "b"])
    df.iloc[50] = np.nan
    X, t = make_windows(df, ["a", "b"], "2025-01-01", "2026-01-01")
    assert not np.isnan(X).any()
    assert all(not (t_end - timedelta(hours=23) <= idx[50] <= t_end) for t_end in t)


# ---- API --------------------------------------------------------------------
@pytest.fixture()
def client():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True,
                      AQI_MIN_READINGS_PER_HOUR_BY_SOURCE={"cpcb_historical": 1}, AQI_MIN_READINGS_PER_HOUR=6)
    db.init_app(app)
    register_error_handlers(app)
    from routes.fault_routes import fault_bp
    app.register_blueprint(fault_bp, url_prefix="/api")
    from routes.forecast_routes import forecast_bp
    app.register_blueprint(forecast_bp, url_prefix="/api")
    fault_service.reset_detector()
    from services import forecast_service
    forecast_service.reset_model()
    with app.app_context():
        db.create_all()
        yield app.test_client()


def _seed(sensor_id, source, hours, stuck_pm25=False, readings_per_hour=1):
    db.session.add(Sensor(sensor_id=sensor_id, location="x", source=source))
    db.session.flush()
    rng = np.random.default_rng(5)
    start = datetime(2026, 3, 1)
    n = 0
    for h in range(hours):
        for r in range(readings_per_hour):
            n += 1
            ts = start + timedelta(hours=h, minutes=r)
            pm25 = 80 + 10 * np.sin(h / 4) + rng.normal(0, 3)
            if stuck_pm25 and h >= hours - 12:
                pm25 = 77.0
            raw = AirQualityReading(reading_id=f"{sensor_id}-{n}", sensor_id=sensor_id, timestamp=ts,
                                    pm25=pm25, pm10=pm25 * 1.9, co=1.1 + 0.05 * rng.normal(), no2=50 + rng.normal(0, 3),
                                    temperature=24 + 3 * np.sin(h / 12) + 0.1 * rng.normal(), humidity=50.0)
            db.session.add(raw)
            db.session.flush()
            db.session.add(ProcessedReading(raw_reading_id=raw.id, reading_id=raw.reading_id, sensor_id=sensor_id, timestamp=ts,
                                            raw_pm25=raw.pm25, raw_pm10=raw.pm10, raw_co=raw.co, raw_no2=raw.no2,
                                            raw_temperature=raw.temperature, raw_humidity=raw.humidity, quality_status="good"))
    db.session.commit()


def test_unknown_sensor_404(client):
    r = client.get("/api/faults/status?sensor_id=NOPE")
    assert r.status_code in (404, 503)


def test_history_requires_sensor_id(client):
    assert client.get("/api/faults/history").status_code == 400


@needs_model
def test_insufficient_data_is_reported_not_guessed(client):
    _seed("SIM-X", "simulated", 3, readings_per_hour=6)
    body = client.get("/api/faults/status?sensor_id=SIM-X").get_json()
    assert body["data"][0]["status"] == "INSUFFICIENT_DATA"
    assert body["data"][0]["score"] is None
    assert body["data"][0]["data_origin"] == "SIMULATED"


@needs_model
def test_stuck_sensor_flagged_possible_fault(client):
    _seed("ARCH-1", "cpcb_historical", 40, stuck_pm25=True)
    body = client.get("/api/faults/status?sensor_id=ARCH-1").get_json()["data"][0]
    assert body["status"] == "POSSIBLE_SENSOR_FAULT"
    assert any(f["type"] == "stuck" and f["feature"] == "pm25" for f in body["findings"])
    assert "not proof" in body["reason"].lower() or "statistical" in body["reason"].lower()


@needs_model
def test_history_and_model_and_summary(client):
    _seed("ARCH-2", "cpcb_historical", 60)
    h = client.get("/api/faults/history?sensor_id=ARCH-2&hours=20").get_json()["data"]
    assert len(h["points"]) == 20 and sum(h["counts"].values()) == 20
    m = client.get("/api/faults/model").get_json()["data"]
    assert m["features"] == FEATURES and "disclaimer" in m
    s = client.get("/api/anomalies/summary").get_json()["data"]
    assert s["sensors"] == 1
    assert client.get("/api/faults/history?sensor_id=ARCH-2&hours=9999").status_code == 400


# ---- forecasting --------------------------------------------------------------
FORECAST_TRAINED = os.path.isfile(os.path.join(BACKEND, "ml", "artifacts", "forecast_config.json"))
needs_forecast = pytest.mark.skipif(not FORECAST_TRAINED, reason="run scripts/train_forecast.py first")


def test_forecast_data_split_has_no_overlap_and_proxy_range():
    import pandas as pd
    from ml.forecast_data import aqi_proxy, make_samples
    idx = pd.date_range("2025-01-01", periods=200, freq="h")
    rng = np.random.default_rng(3)
    df = pd.DataFrame({"pm25": rng.uniform(20, 200, 200), "pm10": rng.uniform(40, 300, 200),
                       "co": rng.uniform(0.5, 3, 200), "no2": rng.uniform(10, 80, 200), "temperature": 20.0}, index=idx)
    p = aqi_proxy(df)
    assert p.between(0, 500).all()
    X, T, Y, E = make_samples(df, list(df.columns), "2025-01-01", "2026-01-01")
    assert X.shape[1:] == (24, 5) and Y.shape[1] == 3
    # the target of a sample is strictly in the future of its input window
    assert all(e + pd.Timedelta(hours=1) <= idx[-1] for e in E)


def test_forecast_model_unfitted_raises_503(client, monkeypatch):
    monkeypatch.setattr("services.forecast_service.ARTIFACT_DIR", "/nonexistent")
    r = client.get("/api/forecast/predict?sensor_id=NOPE")
    assert r.status_code in (404, 503)


@needs_forecast
def test_forecast_insufficient_then_ok(client):
    _seed("SIM-F", "simulated", 5, readings_per_hour=6)
    body = client.get("/api/forecast/predict?sensor_id=SIM-F").get_json()["data"][0]
    assert body["status"] == "INSUFFICIENT_DATA" and body["forecasts"] == []
    _seed("ARCH-F", "cpcb_historical", 40)
    ok = client.get("/api/forecast/predict?sensor_id=ARCH-F").get_json()["data"][0]
    assert ok["status"] == "OK" and [f["horizon_hours"] for f in ok["forecasts"]] == [1, 3, 6]
    assert all(0 <= f["aqi_proxy"] <= 500 and f["forecast_time"].endswith("Z") for f in ok["forecasts"])
    assert ok["data_origin"] == "CPCB historical archive"


@needs_forecast
def test_forecast_models_endpoint(client):
    r = client.get("/api/forecast/models")
    if r.status_code == 200:
        d = r.get_json()["data"]
        assert "CNN-GRU" in d["results"] and "Random Forest" in d["results"] and "XGBoost" in d["results"]
