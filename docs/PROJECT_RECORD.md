# Pulse Air - Project Development Record

Last updated: 2026-11-23

## Status overview

| Task | Status |
|---|---|
| 1. Project foundation | Completed and tested |
| 2. Sensor simulation and data ingestion | Completed and tested |
| 3. CPCB data collection, preprocessing, Kalman filter | Not started |
| 4. CPCB AQI engine | Not started |
| 5. VAE fault detection | Not started |
| 6. CNN-GRU forecasting | Not started |
| 7. System integration, alerts, analytics | Not started |
| 8. Testing, evaluation, deployment, report | Not started |

## Task 2: Sensor simulation and data ingestion

### Completed modules
- Multi-sensor simulator (3 sensors, 3 air-quality conditions, measurement noise, retries, logging, speed and interval options)
- Ingestion pipeline: structure validation, sensor verification, range validation, duplicate detection, raw storage
- Rejection log and ingestion statistics
- Paginated history, latest reading per sensor, sensor connectivity
- Flask-Migrate migrations and an automated pytest suite
- Dashboard: pipeline overview, sensor grid, live readings table, simulation indicator

### Files created
- backend: models/ingestion_rejection.py; services/validation_service.py, ingestion_service.py, stats_service.py; routes/ingestion_routes.py; migrations/ (initial migration 7077b61ec2e8); tests/ (conftest.py, test_ingestion_api.py, test_history_api.py, test_stats_and_sensors.py, test_persistence.py); scripts/ (inspect_schema.py, check_constraints.py, check_ingestion.py, check_api.py, db_summary.py); pytest.ini; requirements-dev.txt
- simulator: simulation_config.py, sensor_simulator.py, check_simulator.py
- frontend: utils/connectivity.js; components/ConnectivityBadge.jsx, PipelineOverview.jsx, SensorGrid.jsx
- docs/PROJECT_RECORD.md

### Files modified
- backend: app.py (factory only), config.py, requirements.txt, database/db.py, models/ (sensor, air_quality_reading, __init__), utils/ (responses, validators), services/ (sensor_service, reading_service), routes/ (air_quality_routes, sensor_routes, __init__)
- simulator: .env.example
- frontend: services/airQualityService.js, utils/format.js, components/ (StatCard, SensorStatusCard, ReadingsTable), pages/ (Dashboard, Sensors)
- README.md, .gitignore

### Files removed
- simulator/simulate_sensor.py (replaced by sensor_simulator.py)

### APIs
- POST /api/sensor/data (201, 400, 404, 409)
- GET /api/air-quality/current (latest reading per sensor)
- GET /api/air-quality/history (sensor_id, start_time, end_time, page, per_page, order)
- GET /api/sensors (adds readings_count, last_reading_at, last_received_at, connectivity)
- GET /api/ingestion/stats
- Unchanged from Task 1: GET /api/health, POST /api/sensors

### Database changes (migration 7077b61ec2e8)
- air_quality_readings: reading_id (unique), received_at, unique (sensor_id, timestamp), CHECK constraints (non-negative pollutants, humidity 0-100), index on timestamp, foreign key to sensors (now enforced in SQLite)
- sensors: measurement_limits (optional JSON override of validation ranges)
- New table ingestion_rejections
- Raw readings are append-only. Filtered, anomaly, AQI and prediction tables arrive in later tasks.

### Models trained
None. No machine learning in Task 2.

### Testing performed
- pytest, result at completion: **PASTE the final pytest summary line here (for example: NN passed in N.NNs)**
- Offline simulator checks (check_simulator.py): ranges, condition coverage, continuity, differences between sensors
- Live end-to-end run from an empty database: three sensors registered by the simulator, readings stored, rejected and duplicate readings detected, statistics correct, data persisted across a Flask restart, dashboard showing live data
- Frontend production build (npm run build)

### Design decisions worth remembering
- Timestamps must carry a timezone and are stored as naive UTC. Connectivity uses the server's receive time, not the sensor's own clock.
- Physical plausibility between values (for example PM10 vs PM2.5) is deliberately NOT validated at ingestion. That question belongs to fault detection (Task 5).
- The simulator produces clean, normal behaviour only. Synthetic faults will be added with labels in Task 5.
- Simulation "Active/Idle" on the dashboard is inferred from sensor connectivity. There is no control channel between React and the simulator.

### Known issues and limitations
- No authentication on the API (acceptable for local development, required before any deployment).
- Sensor measurement_limits can only be set directly in the database; the registration API does not accept it yet.
- Timestamps have one-second precision.
- The API runs on Flask's development server. SQLite is adequate for this write rate, and PostgreSQL remains an option.
- No frontend automated tests yet.
- The dashboard refreshes by polling every 5 seconds.

### Pending work
- AQI is not calculated (Task 4). Filtered readings and the Kalman filter (Task 3).

## Next task

**Task 3: Historical dataset collection and preprocessing.** Start with CPCB data. Inspect the real files first (columns, frequency, missing values, units, station IDs) before writing any preprocessing code. Decide how historical station data is stored separately from simulated sensor data, then implement the Kalman filter and a separate table for filtered readings.