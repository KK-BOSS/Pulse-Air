# AQI forecasting - model comparison

Station: CPCB Anand Vihar (real data). Input: last 24 h of pm25, pm10, co, no2, temperature + hour of day. Target: hourly AQI proxy (max CPCB sub-index of PM2.5, PM10, NO2, CO); not the official 24 h AQI.
Samples: train 12163, validation 3089, test 7413 (chronological 2020-23 / 2024 / 2025-26).

## Train set - average over +1h, +3h, +6h

| Model | MAE | RMSE | R2 |
|---|---|---|---|
| Persistence | 55.8 | 82.0 | 0.591 |
| Ridge | 46.3 | 62.7 | 0.769 |
| Random Forest | 27.2 | 38.9 | 0.916 |
| XGBoost | 26.3 | 36.1 | 0.924 |
| CNN-GRU | 40.7 | 57.6 | 0.806 |

## Val set - average over +1h, +3h, +6h

| Model | MAE | RMSE | R2 |
|---|---|---|---|
| Persistence | 63.6 | 91.4 | 0.506 |
| Ridge | 51.9 | 71.1 | 0.711 |
| Random Forest | 52.5 | 72.2 | 0.702 |
| XGBoost | 52.2 | 71.6 | 0.704 |
| CNN-GRU | 52.5 | 72.6 | 0.697 |

## Test set - average over +1h, +3h, +6h

| Model | MAE | RMSE | R2 |
|---|---|---|---|
| Persistence | 62.1 | 90.6 | 0.530 |
| Ridge | 52.8 | 72.8 | 0.709 |
| Random Forest | 50.5 | 70.7 | 0.725 |
| XGBoost | 49.7 | 69.6 | 0.733 |
| CNN-GRU | 50.6 | 70.8 | 0.724 |

## Test set per horizon (MAE / RMSE / R2)

| Model | +1h | +3h | +6h |
|---|---|---|---|
| Persistence | 35.1 / 56.8 / 0.83 | 64.4 / 94.4 / 0.53 | 86.8 / 120.6 / 0.23 |
| Ridge | 35.3 / 53.4 / 0.85 | 56.4 / 77.2 / 0.69 | 66.6 / 87.8 / 0.59 |
| Random Forest | 33.6 / 51.6 / 0.86 | 53.6 / 74.5 / 0.71 | 64.4 / 86.0 / 0.61 |
| XGBoost | 33.4 / 50.9 / 0.86 | 52.5 / 73.7 / 0.71 | 63.1 / 84.3 / 0.63 |
| CNN-GRU | 32.9 / 51.3 / 0.86 | 53.6 / 75.0 / 0.70 | 65.3 / 86.0 / 0.61 |

Best on validation (average MAE): **Ridge**. Test data was not used for any choice.
AQI units are index points (0-500 scale).