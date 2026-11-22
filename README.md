# Pulse Air - Fault-Aware Air Quality Monitoring and Prediction System

Final-year B.Tech project. **Phase 1** is the foundation: a Flask API, a SQLite
database, a simulated sensor and a React dashboard.

Not included yet (later phases): Kalman filtering, AQI calculation, VAE fault
detection and CNN-GRU prediction. The AQI card shows "Pending Calculation".

> The data in Phase 1 comes from a **simulator**, not from physical sensors.
> Simulated sensor IDs start with `SIM`, and the dashboard labels them as simulated.

## Structure

```
PULSE-AIR/
  backend/     Flask API (routes -> services -> models -> SQLite)
  simulator/   Standalone script that sends simulated readings
  frontend/    React + Vite + Tailwind dashboard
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
pip install -r requirements.txt
Copy-Item .env.example .env
```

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
| Flask | `backend` | `.\venv\Scripts\Activate.ps1` then `python app.py` |
| React | `frontend` | `npm run dev` |
| Simulator | `simulator` | `..\backend\venv\Scripts\Activate.ps1` then `python simulate_sensor.py --interval 3` |

Open http://localhost:5173/. Stop any of them with Ctrl+C.

## API

All responses use `{"success": true, "message": "...", "data": ...}` or
`{"success": false, "error": {"code": "...", "message": "..."}}`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Backend and database status |
| GET | `/api/sensors` | List sensors |
| POST | `/api/sensors` | Register a sensor |
| POST | `/api/sensor/data` | Store a reading |
| GET | `/api/air-quality/current` | Latest reading (`?sensor_id=`) |
| GET | `/api/air-quality/history` | Past readings (`sensor_id`, `limit`, `start`, `end`) |

Units: PM2.5, PM10 and NO2 in µg/m³, CO in mg/m³, temperature in °C, humidity in %.

## Configuration

Settings live in `.env` files (copy each `.env.example`):

- `backend/.env`: `DATABASE_URL`, `CORS_ORIGINS`, `PORT` and others
- `frontend/.env`: `VITE_API_BASE_URL`
- `simulator/.env`: `API_BASE_URL`, `SENSOR_ID`, `INTERVAL_SECONDS`

To move to PostgreSQL later, install a driver (for example `psycopg2-binary`)
and set `DATABASE_URL` in `backend/.env`.