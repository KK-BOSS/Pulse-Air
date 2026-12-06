# Task 6 – AQI Forecasting (CNN-GRU vs baselines)

Project: Pulse Air · Author: Krishna (KK-BOSS)

## 1. What was built
A forecaster that predicts the hourly AQI proxy 1, 3 and 6 hours ahead from the last 24 hours of a sensor, and a comparison of
CNN-GRU against Persistence, Ridge, Random Forest and XGBoost on the same chronological split.
CPCB data is hourly, so 15/30-minute horizons are not possible with it; 1 h is the shortest horizon.

## 2. Target and inputs
* Target: AQI proxy = highest CPCB sub-index over PM2.5, PM10, NO2, CO (the pollutants the sensor measures) for that hour. It is a
  proxy; the official AQI uses 24 h / 8 h averages.
* Inputs: last 24 h of PM2.5, PM10, CO, NO2, temperature (chosen by correlation, see Task 5 doc) + hour of day (sin, cos) + the current AQI proxy.
* Models predict the CHANGE from the current proxy; the current value is added back.

## 3. Data and split
Anand Vihar hourly files, 2020-2026. Train 2020-2023 (12163 samples), validation 2024 (3089), test 2025-2026 (7413).
Samples use only real hours (no filled-in values); the scaler is fitted on train only; validation picks the early-stopping point and the
reported "best model"; the test set was never used for a choice.

## 4. Models
Persistence (repeat current value), Ridge, Random Forest (200 trees), XGBoost (400 trees per horizon), CNN-GRU
(2 x Conv1d(32) -> GRU(64) -> dense, Huber loss, early stopping).

## 5. Results (average over +1, +3, +6 h; MAE in AQI points / R2)

| Model | Train | Validation | Test |
|---|---|---|---|
| Persistence | 55.8 / 0.591 | 63.6 / 0.506 | 62.1 / 0.530 |
| Ridge | 46.3 / 0.769 | 51.9 / 0.711 | 52.8 / 0.709 |
| Random Forest | 27.2 / 0.916 | 52.5 / 0.702 | 50.5 / 0.725 |
| XGBoost | 26.3 / 0.924 | 52.2 / 0.704 | 49.7 / 0.733 |
| CNN-GRU | 40.7 / 0.806 | 52.5 / 0.697 | 50.6 / 0.724 |

Test MAE by horizon:

| Model | +1 h | +3 h | +6 h |
|---|---|---|---|
| Persistence | 35.1 | 64.4 | 86.8 |
| Ridge | 35.3 | 56.4 | 66.6 |
| Random Forest | 33.6 | 53.6 | 64.4 |
| XGBoost | 33.4 | 52.5 | 63.1 |
| CNN-GRU | 32.9 | 53.6 | 65.3 |

Reading: every learned model clearly beats Persistence (test R2 about 0.71-0.73 vs 0.53, and the gap grows with the horizon).
The four learned models are within about 3 AQI points of each other, so CNN-GRU is not clearly better than XGBoost here; XGBoost has the
lowest test error, CNN-GRU is best at +1 h. Random Forest and XGBoost fit the training set much more closely (train R2 about 0.92) than
the validation/test sets, i.e. they overfit more. Hourly Delhi AQI is noisy, which limits every model.

## 6. Files
backend/ml/{forecast_data,forecast_models}.py, backend/ml/artifacts/{forecast_cnngru.pt,forecast_config.json}, backend/scripts/train_forecast.py,
backend/services/forecast_service.py, backend/routes/forecast_routes.py, backend/tests/test_fault_api.py (now also forecast tests),
backend/reports/forecast/*, frontend/src/pages/Forecast.jsx, frontend/src/services/forecastService.js.

## 7. API (GET, under /api)
`/forecast/predict[?sensor_id=]` (status OK or INSUFFICIENT_DATA, forecasts for +1/+3/+6 h with category and forecast_time),
`/forecast/models` (all models, train/val/test metrics, test series). Unknown sensor 404; untrained model 503.

## 8. Known limitations
1. The forecast target is an hourly AQI proxy, not the official AQI.
2. One station, one seed; differences of a few AQI points between models are within noise.
3. Trained on CPCB data; simulated sensors need 24 complete hours (6 readings/hour) before a forecast is shown.
4. The API serves CNN-GRU only (the project's chosen model); other models are reported for comparison.
5. No stored forecast history, no live forecast-vs-actual tracking yet.

## 9. Later optimization (reminder)
Hyper-parameter search, multi-seed averages, walk-forward validation, weather/wind inputs, longer horizons, attention, ensembling
CNN-GRU with XGBoost, official 24 h AQI as target, per-season evaluation, stored forecasts compared with actuals.
