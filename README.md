# Pulse Air - Fault-Aware Air Quality Monitoring and Prediction System

Final-year B.Tech project, Group 331, School of Computer Science Engineering and
Technology, Bennett University.

Authors: Krishna Khanna (E23CSEU0582) and Vidhi Bhatnagar (E23CSEU1365).
Project guide: Dr. Shiv Shankar Prasad Shukla. Dean: Dr. Abhay Bansal.

Pulse Air takes readings from air quality sensors, keeps the raw data untouched,
smooths it with a Kalman filter written from scratch, computes the Indian CPCB
AQI, checks each sensor for faults with a VAE plus explicit rules, and forecasts
AQI 1, 3 and 6 hours ahead with a CNN-GRU compared against four baselines.

> Live sensor data in this project comes from a **simulator**, not from physical
> sensors. Simulated sensor IDs start with `SIM` and the dashboard labels them as
> SIMULATED. Real evaluation data is the CPCB hourly archive for Anand Vihar,
> Delhi. Raw readings are append-only and are never overwritten.

## Status

| Task | Content | State |
|---|---|---|
| 1-2 | Flask API, SQLite, multi-sensor simulator, ingestion pipeline, React dashboard | Done |
| 3 | CPCB historical data and from-scratch Kalman filtering | Done |
| 4 | CPCB AQI engine | Done |
| 3B | Delhi-calibrated simulator and correlation-based parameter selection | Done |
| 5 | VAE fault detection (VAE + stuck, spike, drift rules), API and Fault Detection page | Done |
| 6 | CNN-GRU forecasting with baselines, API and Forecast page | Done |

Planned after submission: tuning of the VAE and CNN-GRU, cross-sensor drift
checks, more stations and real hardware faults (see Limitations).

## Structure

```
PULSE-AIR/
  backend/     Flask API: routes -> services -> models -> SQLite (+ migrations, tests)
               ml/ (VAE, fault rules, forecasting), scripts/ (training), reports/
  simulator/   Standalone multi-sensor simulator (talks to the API over HTTP only)
  frontend/    React + Vite + Tailwind dashboard
  docs/        Project development record and task write-ups
```

## Requirements

- Python 3.10+
- Node.js 20.19+

## First-time setup (Windows, PowerShell)

Backend:
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pip install -r requirements_vae.txt
Copy-Item .env.example .env
$env:FLASK_APP = "app:create_app"
flask db upgrade
```

`requirements_vae.txt` adds numpy, pandas, torch, matplotlib, scikit-learn and
xgboost for Tasks 5 and 6. `flask db upgrade` creates the SQLite database from
the migrations in `backend/migrations`. Run it again after pulling changes that
add a migration.

Simulator (uses the backend's virtual environment):
```powershell
cd simulator
..\backend\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Frontend:
```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

## Running (three terminals)

| Terminal | Folder | Commands |
|---|---|---|
| Flask | `backend` | `.\venv\Scripts\Activate.ps1`, `$env:FLASK_APP = "app:create_app"`, `python app.py` |
| Simulator | `simulator` | `..\backend\venv\Scripts\Activate.ps1`, `python sensor_simulator.py` |
| React | `frontend` | `npm run dev` |

Open http://localhost:5173/. Stop any program with Ctrl+C. Pages: AQI, Fault
Detection (`/faults`) and Forecast (`/forecast`).

### Simulator options

```powershell
python sensor_simulator.py --interval 10             # a reading every 10 s (presets 5, 10, 30)
python sensor_simulator.py --interval 5 --speed 5    # five times faster
python sensor_simulator.py --sensors SIM-001,SIM-002 --count 20
python sensor_simulator.py --scenario poor           # force a pollution episode
python sensor_simulator.py --episode-scale 0.1       # conditions change quickly
python sensor_simulator.py --model delhi --month 11  # Delhi-calibrated statistics for a month
python sensor_simulator.py --model legacy            # the original generic model
python sensor_simulator.py --no-empty-sensor         # do not register SIM-EMPTY
python sensor_simulator.py --seed 42 --log-file logs/simulator.log
```

The default `delhi` model makes SIM-001, SIM-002 and SIM-003 follow the
statistics of Anand Vihar, Chandni Chowk and Ashok Vihar. `SIM-EMPTY` is
registered but never sends readings, to test the empty case. The simulator
retries failed requests with the same `reading_id` (so a retry can never create a
duplicate) and logs every submission. Fault status and forecasts for simulated
sensors appear after about 24 complete hours of running.

## Ingestion pipeline

```
Simulator -> POST /api/sensor/data
  1. Structure validation (fields, types, no NaN/infinity, timestamp with timezone)
  2. Sensor verification (must be registered)
  3. Range validation (defaults in config, optional per-sensor override)
  4. Duplicate detection (reading_id, and sensor + timestamp)
  5. Raw storage -> SQLite
Rejected readings are recorded in the ingestion_rejections table.
```

Cleaning and Kalman filtering write to separate tables; raw rows are never
changed.

## Fault detection and forecasting

Inputs were chosen by Spearman correlation with an hourly AQI proxy (the highest
CPCB sub-index in each hour) on the Anand Vihar archive: PM2.5, PM10, NO2, CO and
temperature are used.

Data is split by time with no look-ahead: train 2020-2023, validation 2024, test
2025-2026.

- **Faults:** a VAE (120-64-32-8-32-64-120, loss MSE + 0.2 KL) plus rules for
  stuck values, spikes and drift. Status is NORMAL, ANOMALY_DETECTED,
  POSSIBLE_SENSOR_FAULT or INSUFFICIENT_DATA (fewer than 24 complete hours). A
  high score means an unusual pattern, not proven hardware damage.
- **Forecast:** CNN-GRU for +1, +3 and +6 hours, compared with Persistence,
  Ridge, Random Forest and XGBoost.

Train the models (needs the Anand Vihar CPCB archive CSVs, see
`docs/TASK_5_VAE_FAULT_DETECTION.md` and `docs/TASK_6_FORECASTING.md`):
```powershell
cd backend
python scripts/train_vae.py
python scripts/train_forecast.py
```
Model files go to `backend/ml/artifacts` and reports to `backend/reports/vae` and
`backend/reports/forecast`. If they are missing, the fault and forecast endpoints
return `503 MODEL_NOT_TRAINED`.

### Results (test set 2025-2026, Anand Vihar)

Fault detection: 93.9% of real test windows are NORMAL. On synthetic faults
injected into real windows the detector finds 77.7% of stuck, 40.7% of spike and
6.8% of drift faults (VAE alone: 2.2%, 2.6%, 2.8%).

Forecasting, average over +1, +3, +6 h:

| Model | Test MAE (AQI points) | Test R2 |
|---|---|---|
| Persistence | 62.1 | 0.53 |
| Ridge | 52.8 | 0.71 |
| Random Forest | 50.5 | 0.72 |
| XGBoost | 49.7 | 0.73 |
| CNN-GRU | 50.6 | 0.72 |

The four learned models are close. XGBoost has the lowest test error; the
CNN-GRU is competitive, not better.

### Limitations

- Fault results use synthetic faults on real data; there are no labelled real
  hardware faults.
- Drift detection is weak (6.8%).
- The forecast target is an hourly AQI proxy, not the official 24-hour AQI.
- Training used one station and one random seed.
- The CPCB breakpoint table should be checked against the official document
  before public use.

## API

Responses use `{"success": true, "message": "...", "data": ..., "meta": ...}` or
`{"success": false, "error": {"code": "...", "message": "...", "details": ...}}`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Backend and database status |
| GET | `/api/sensors` | Sensors with reading count, last reading and connectivity |
| POST | `/api/sensors` | Register a sensor |
| POST | `/api/sensor/data` | Ingest a reading (201, 400, 404, 409) |
| GET | `/api/air-quality/current` | Latest reading of each sensor (`?sensor_id=`) |
| GET | `/api/air-quality/history` | Paginated readings: `sensor_id`, `start_time`, `end_time`, `page`, `per_page`, `order` |
| GET | `/api/ingestion/stats` | Received, stored and rejected counts and latest ingestion time |
| GET | `/api/faults/status` | Fault status of each sensor (`?sensor_id=`) |
| GET | `/api/faults/history` | Status history (`sensor_id`, `hours`, up to 240) |
| GET | `/api/faults/model` | VAE configuration and thresholds |
| GET | `/api/faults/evaluation` | Stored fault evaluation results |
| GET | `/api/anomalies/summary` | Summary of anomalies |
| GET | `/api/forecast/predict` | +1, +3, +6 h forecast (`?sensor_id=`) |
| GET | `/api/forecast/models` | Model comparison table |

A reading contains: `reading_id`, `sensor_id`, `timestamp` (ISO-8601 with a
timezone, for example `2026-11-23T08:15:00Z`), `pm25`, `pm10`, `no2` (ug/m3),
`co` (mg/m3), `temperature` (deg C) and `humidity` (%).

## Tests

```powershell
cd backend
python -m pytest
```

Every test uses its own temporary database. The suite covers valid and invalid
readings, duplicates, history filters, pagination, statistics, persistence across
a server restart, the real migration files, the fault rules and data windows, and
the fault and forecast APIs.

Developer utilities in `backend/scripts`: `db_summary.py` (what is stored),
`inspect_schema.py` (tables and indexes), `check_api.py`, `check_ingestion.py`
and `check_constraints.py`.

## Configuration

Copy each `.env.example` to `.env`:

- `backend/.env`: `DATABASE_URL`, `CORS_ORIGINS`, `PORT` and others
- `frontend/.env`: `VITE_API_BASE_URL`
- `simulator/.env`: `API_BASE_URL`, `INTERVAL_SECONDS`, `SPEED`

Validation limits, connectivity thresholds and page sizes live in
`backend/config.py`. To move to PostgreSQL, install a driver such as
`psycopg2-binary`, set `DATABASE_URL`, and run `flask db upgrade`.

## Data and references

Real data: CPCB hourly archive for Anand Vihar, Delhi (2020-2026), from the CPCB
Central Control Room portal. Simulated data comes from this repository's own
simulator. The full bibliography is in the project report; key sources are the
CPCB National Air Quality Index report (2014), Kumar et al. (2015), Christakis et
al. (2024), Fahrmann et al. (2022) and Sarkar et al. (2022).