# Pulse Air - Project Development Record

Last updated: 2026-12-05

## Status overview

| Task | Status |
|---|---|
| 1. Project foundation | Completed and tested |
| 2. Sensor simulation and data ingestion | Completed and tested |
| 3. Preprocessing and Kalman filter | Completed and tested (simulated data). CPCB historical data collected but not yet used |
| 4. CPCB AQI engine | Completed and tested. No valid AQI yet on live data (see Task 4) |
| 5. VAE fault detection | Not started |
| 6. CNN-GRU forecasting | Not started |
| 7. System integration, alerts, analytics | Not started |
| 8. Testing, evaluation, deployment, report | Not started |

Whole backend suite after Task 4: **352 passed**. Git tags: `task-2-complete`, `task-4-complete`.

## Task 1: Project foundation

Flask REST API (application factory), SQLite with SQLAlchemy and Flask-Migrate, and a React + Vite + Tailwind dashboard that reads everything from the API (Axios services, Recharts, React Router). No machine learning. AQI shown as "Pending Calculation" until Task 4. Endpoints from this task: `GET /api/health`, `POST /api/sensors`. Tables: `sensors`, `air_quality_readings`.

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

## Task 3: Preprocessing and Kalman filter

### Completed modules
- Scalar random-walk Kalman filter written from scratch (no filter library): predict `x- = x`, `P- = P + Q*dt`; gain `K = P-/(P- + R)`; update `x = x- + K(z - x-)`. Missing value: predict only. Silence over 300 s: reset. Out-of-order timestamps raise an error. Suspected outliers get a larger R. Variance inflated after a confirmed level shift.
- Rolling outlier detector (median absolute deviation) using past data only. Outliers are flagged, never deleted. A persistent same-side streak becomes a `level_shift` and the window is rebased.
- Missing-value handler: never zero-fills; at most 6 consecutive predictions, then the filtered value stays empty.
- Data-quality flags (missing, invalid, outlier, level_shift, imputed, gap_reset) and reading status (good, suspect, degraded, poor).
- Processing service with resumable per-sensor state, processing API and a Processing dashboard page (raw vs filtered chart, quality badges, Run button).

### Files created
- backend: preprocessing/ (kalman_filter.py, outlier_detection.py, missing_value_handler.py, data_quality.py, processor.py); models/processed_reading.py, filter_state.py; services/preprocessing_service.py, processed_reading_service.py; routes/processing_routes.py; migrations/versions/ba306ceeef30_add_processed_readings_and_filter_states.py; scripts/run_preprocessing.py, check_preprocessing.py, check_hours.py; tests/ (test_kalman_filter.py, test_data_quality.py, test_outlier_detection.py, test_missing_value_handler.py, test_processor.py, test_processed_models.py, test_preprocessing_service.py, test_processing_api.py)
- frontend: pages/Processing.jsx

### Files modified
- backend: config.py (PREPROCESSING_* settings), models/__init__.py, routes/__init__.py
- frontend: services/airQualityService.js, App.jsx, components/Sidebar.jsx
- .gitignore (reference data folders)

### APIs
- POST /api/processing/run (optional sensor_id, batch_size 1 to 5000)
- GET /api/processing/readings (history filters + quality_status)
- GET /api/processing/current (latest processed reading per sensor)
- GET /api/processing/stats

### Database changes (migration ba306ceeef30)
- processed_readings: raw_* and filtered_* values for pm25, pm10, co, no2, temperature, humidity; quality_status; quality_flags (JSON). Unique on raw_reading_id and on (sensor_id, timestamp); foreign key to the raw reading with ON DELETE RESTRICT.
- filter_states: Kalman and outlier state per (sensor_id, parameter), so processing resumes exactly where it stopped.
- Raw readings are never modified. A reading older than the last processed one is stored as `poor` with flag `late_arrival` and no filtered values.

### Models trained
None. The Kalman filter has fixed noise settings (config), no learning.

### Testing performed
- pytest: 208 passed at the end of Task 3.
- Evaluated on a synthetic stream with known truth (regime switches, spikes), because the simulator database has no true values.
- Real data: 13,321 raw readings from 3 sensors (22-24 Nov 2026) processed. Before tuning: 12,177 good, 1,063 suspect, 21 degraded. **Re-run `python scripts/check_preprocessing.py` and paste the counts after tuning here.**

### Design decisions worth remembering
- Every decision uses past readings only (no look-ahead).
- Tuning: a real level shift was being flagged as a run of outliers (too many `suspect`). A confirmed level shift now rebases the window, is no longer `suspect`, and widens the filter variance (OUTLIER_PERSIST 5 to 3, PREPROCESSING_LEVEL_SHIFT_BOOST).
- A bug introduced during tuning (a dropped filter step call) was caught by the tests (36 failures) and fixed.

### Known issues and limitations
- Parts of the Task 3 specification were truncated when supplied; the processing API, dashboard page, tests and definition of done were completed by design.
- CPCB historical data was collected for later tasks (Anand Vihar hourly 2020-2026 and other stations) but is not used by the pipeline yet. Known problems: unit shift around 2024 (PM2.5 about 972 to about 740), PM2.5 saturating near 998, empty columns at some stations, one station with 13% coverage in 2020.
- Historical data and reference files are kept out of git (`/Database/`, `/data/`).

## Task 4: CPCB AQI calculation engine

### Completed modules
- CPCB NAQI engine: sub-index formula `Ip = (IHI - ILO)/(BHI - BLO) * (Cp - BLO) + ILO`, overall AQI = maximum valid sub-index (never an average), dominant pollutant, six categories (Good 0-50 to Severe 401-500), health advisories and colours.
- Breakpoints stored as data (`aqi/data/cpcb_breakpoints.json`) and validated on load.
- Rolling windows from filtered data: hourly averages (at least 6 readings per hour), then 24 h for PM2.5, PM10, NO2 (at least 16 hours) and 8 h for CO (at least 6 hours). Past data only. Rows with status `poor` and values flagged imputed, missing or invalid are excluded.
- A valid AQI needs at least 3 valid pollutants including PM2.5 or PM10; otherwise the record is `insufficient_data` with no number and a reason. No provisional values.
- Calculation service writing one `aqi_records` row per processed reading, per-sensor transactions, restartable.
- AQI API and AQI dashboard page (current card, pollutant breakdown, category scale, advisory, data availability, hourly/daily history chart, Calculate button).

### Files created
- backend: aqi/ (__init__.py, aqi_calculator.py, aqi_categories.py, breakpoints.py, health_advisory.py, sub_index.py, windowing.py, data/cpcb_breakpoints.json); models/aqi_record.py; services/aqi_service.py, aqi_query_service.py; routes/aqi_routes.py; migrations/versions/314a60dc081f_add_aqi_records.py; scripts/run_aqi.py, check_aqi_db.py; tests/ (test_aqi_breakpoints.py, test_aqi_sub_index.py, test_aqi_calculator.py, test_aqi_record.py, test_aqi_windowing.py, test_aqi_service.py, test_aqi_api.py)
- frontend: pages/AirQualityIndex.jsx, components/AqiPanels.jsx
- docs/PROJECT_RECORD.md (this update)

### Files modified
- backend: config.py (AQI_BATCH_SIZE, AQI_MIN_READINGS_PER_HOUR), models/__init__.py, routes/__init__.py
- frontend: services/airQualityService.js, App.jsx, components/Sidebar.jsx

### APIs
- GET /api/aqi/current (latest record per sensor, with location, colour, advisory)
- GET /api/aqi/history (sensor_id, start_time and end_time with timezone, status, page, per_page, order, resolution raw|hourly|daily)
- GET /api/aqi/details/<sensor_id> (per-pollutant windows, hours of data, exclusions, reasons, notes)
- GET /api/aqi/categories
- GET /api/aqi/stats (null, never 0, when no valid record)
- POST /api/aqi/calculate (optional sensor_id, batch_size)

### Database changes (migration 314a60dc081f)
- New table aqi_records: processed_reading_id (unique, FK with ON DELETE RESTRICT), sensor_id, timestamp, sub-index per pollutant, overall_aqi, aqi_category, dominant_pollutant, calculation_status (valid | insufficient_data), pollutants_available, details (JSON), created_at. CHECK constraints keep status and AQI consistent and within 0-500.

### Models trained
None. The AQI is a deterministic calculation.

### Testing performed
- pytest: **352 passed** (144 AQI tests: breakpoints 19, sub-index 27, calculator 39, record 19, windowing 10, service 13, API 17).
- Real data: all 13,321 processed readings have an AQI record, all `insufficient_data`. Each sensor has only 13 distinct hours of data and 16 are needed inside a 24 h window. This is the specified behaviour, not a fault. Seeded test data confirms the valid path (PM2.5 45, PM10 120, CO 1.5, NO2 30 gives AQI 114, Moderate, dominant PM10).
- Dashboard AQI page verified against the live API (insufficient-data state).

### Design decisions worth remembering
- AQI is calculated from averages, never from single 10-second readings, so it needs real hours of data.
- Calculation is separate from ingestion and preprocessing: it only reads `processed_readings` and writes `aqi_records`.
- History is bucketed by the last valid AQI of each hour or day; statistics use valid records only.
- Date filters on the history API must include a timezone (for example `Z`).

### Known issues and limitations
- **The breakpoint table comes from a secondary source and is flagged `verified: false` in the JSON, the API and the dashboard.** Check breakpoints, advisories, colours, rounding and the top-band rule against the official CPCB NAQI publication, then set `verified` to true.
- Assumptions: CO minimum of 6 hourly averages (75% of 8), the 6-readings-per-hour rule, and extrapolating the open-ended top band at the width of the band below (capped at 500).
- Only PM2.5, PM10, NO2 and CO are measured; SO2, O3, NH3 and Pb are not (stated in every record's notes).
- The downloaded CPCB CSVs contain concentrations only, so they cannot validate AQI values.
- No valid AQI on live data until the simulator has run at least about 16 hours inside a 24 h window (it stopped on 24 Nov 2026).

### Pending work
- Verify the breakpoint table, then set `verified: true`.
- Update the real-data result here once the first valid AQI exists.

## Next task

**Task 5: VAE fault detection.** Inspect the data available for training (simulated clean data plus labelled synthetic faults, and the CPCB historical files after cleaning the unit shift and saturation), decide the fault types and labelling, then build the model on chronological splits with no leakage.
