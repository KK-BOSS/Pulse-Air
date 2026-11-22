# Pulse Air - Fault-Aware Air Quality Monitoring and Prediction System

Final-year B.Tech project. This repository currently contains the data
foundation: a Flask API, a SQLite database, a multi-sensor simulator and a
React dashboard.

Not implemented yet (later tasks): CPCB historical data and Kalman filtering,
the CPCB AQI engine, VAE fault detection and CNN-GRU forecasting. The AQI card
shows "Pending Calculation".

> All live data in this stage comes from a **simulator**, not from physical
> sensors. Simulated sensor IDs start with `SIM` and the dashboard labels them
> as simulated. Raw readings are append-only and are never overwritten.

## Structure

```
PULSE-AIR/
  backend/     Flask API: routes -> services -> models -> SQLite (+ migrations, tests)
  simulator/   Standalone multi-sensor simulator (talks to the API over HTTP only)
  frontend/    React + Vite + Tailwind dashboard
  docs/        Project development record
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
Copy-Item .env.example .env
$env:FLASK_APP = "app:create_app"
flask db upgrade
```

`flask db upgrade` creates the SQLite database from the migrations in
`backend/migrations`. Run it again after pulling changes that add a migration.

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

Open http://localhost:5173/. Stop any program with Ctrl+C.

### Simulator options

```powershell
python sensor_simulator.py --interval 10             # a reading every 10 s (presets 5, 10, 30)
python sensor_simulator.py --interval 5 --speed 5    # five times faster
python sensor_simulator.py --sensors SIM-001,SIM-002 --count 20
python sensor_simulator.py --scenario poor           # force a pollution episode
python sensor_simulator.py --episode-scale 0.1       # conditions change quickly
python sensor_simulator.py --seed 42 --log-file logs/simulator.log
```

The simulator registers its three sensors on start-up, retries failed requests
with the same `reading_id` (so a retry can never create a duplicate), and logs
every submission.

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

A reading contains: `reading_id`, `sensor_id`, `timestamp` (ISO-8601 with a
timezone, for example `2026-11-23T08:15:00Z`), `pm25`, `pm10`, `no2` (ug/m3),
`co` (mg/m3), `temperature` (deg C) and `humidity` (%).

## Tests

```powershell
cd backend
python -m pytest
```

Every test uses its own temporary database. The suite covers valid and invalid
readings, duplicates, history filters, pagination, statistics, persistence
across a server restart and the real migration files.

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