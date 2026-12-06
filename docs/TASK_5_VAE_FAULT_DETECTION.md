# Task 5 – VAE Fault and Anomaly Detection

Project: Pulse Air · Author: Krishna (KK-BOSS)

## 1. What was built
A fault/anomaly detector that looks at the last 24 hours of hourly RAW readings of a sensor and returns one of
`NORMAL`, `ANOMALY_DETECTED`, `POSSIBLE_SENSOR_FAULT`, `INSUFFICIENT_DATA` with a severity (LOW, MEDIUM, HIGH, CRITICAL).
It combines a variational auto-encoder (VAE, PyTorch, written in this repository) with transparent rules
(stuck value, spike, drift). Raw values are used, not Kalman-filtered ones, because filtering would hide the faults.

## 2. Parameter selection by correlation (supervisor's suggestion)
For every hour of Anand Vihar (2020-2026) an AQI proxy (highest CPCB sub-index) was computed, then each parameter's
Spearman/Pearson correlation with it and its share of hours as dominant pollutant:

| Parameter | Spearman | Dominant share | Used |
|---|---|---|---|
| PM10 | 0.96 | 52.0% | yes |
| PM2.5 | 0.90 | 34.5% | yes |
| NO2 | 0.51 | 4.0% | yes |
| CO | 0.43 | 6.8% | yes |
| Temperature | -0.43 | 0% | yes |
| NH3, O3, SO2 | 0.26 / -0.18 / 0.11 | - | not measured by the Pulse Air sensor |
| Humidity | 0.03 | 0% | no (no relation to AQI) |

Rule: keep a sensor-measurable parameter if |Spearman| >= 0.30 or it dominates >= 5% of hours.
(The AQI proxy applies the hourly value to the CPCB bands; the official AQI uses 24 h/8 h averages.)

## 3. Data and split (no leakage)
CPCB Anand Vihar hourly files. 24-hour windows of consecutive complete hours; windows never cross a gap or a split border.
Train 2020-2023 (12,547 windows), validation 2024 (3,224), test 2025-2026 (7,629). The scaler (log1p for pollutants, then
mean/std) is fitted on train only. The model, the VAE threshold (99th percentile of validation scores) and the rule
thresholds (false-alarm budget of 1% on validation) never saw the test data.

## 4. Method
* VAE: 120 inputs (24 h x 5 parameters) -> 64 -> 32 -> latent 8 -> 32 -> 64 -> 120; loss = reconstruction MSE + 0.2 x KL; early stopping.
* Anomaly score = the worst parameter's reconstruction error, each divided by its typical training error.
* Severity = score / threshold: >=1 LOW, >=1.5 MEDIUM, >=2.5 HIGH, >=4 CRITICAL.
* Rules: stuck (same value 6 h for PM and NO2, 10 h temperature, 24 h CO); spike (a jump 17x bigger than the window's own typical jump);
  drift (the VAE residual keeps the same sign and size for 12 h).
* Decision: any rule fires -> POSSIBLE_SENSOR_FAULT; else VAE score over limit -> ANOMALY_DETECTED; else NORMAL;
  fewer than 24 complete hours -> INSUFFICIENT_DATA (nothing is guessed or filled in).

## 5. Results (test set 2025-2026; see backend/reports/vae/VAE_RESULTS.md)
Real clean test windows: 93.9% NORMAL, 1.3% ANOMALY_DETECTED, 4.8% POSSIBLE_SENSOR_FAULT (these include real episodes and real freezes in the CPCB file; there is no ground truth).

Synthetic faults injected into real test windows (SYNTHETIC, labelled as such):

| Fault | Detected | Flagged as sensor fault | VAE alone | VAE AUROC |
|---|---|---|---|---|
| Stuck (8-12 h) | 77.7% | 77.6% | 2.2% | 0.52 |
| Spike (x3-6 or +10-15 C) | 40.7% | 39.7% | 2.6% | 0.69 |
| Drift (12 h ramp) | 6.8% | 5.2% | 2.8% | 0.62 |

Honest reading: the rules do almost all the work; the VAE alone separates injected single-parameter faults only weakly,
because Delhi air changes so strongly from hour to hour that a mild fault looks like normal pollution. Slow drift cannot be
told from a pollution trend using one sensor's own history.

## 6. Files
backend/ml/{fault_data,correlation,vae_model,fault_rules,fault_detector}.py, backend/ml/artifacts/{vae.pt,config.json},
backend/scripts/train_vae.py, backend/services/fault_service.py, backend/routes/fault_routes.py, backend/tests/test_fault_api.py,
backend/reports/vae/*, frontend/src/pages/FaultDetection.jsx, frontend/src/services/faultService.js.

## 7. API (all GET, under /api; read-only)
`/faults/status[?sensor_id=]`, `/faults/history?sensor_id=&hours=72` (max 240), `/faults/model`, `/faults/evaluation`, `/anomalies/summary`.
Unknown sensor 404, bad parameters 400, untrained model 503 `MODEL_NOT_TRAINED`.

## 8. Known limitations
1. Detection results are on synthetic faults and a single station; real hardware-fault ground truth does not exist.
2. Drift and mild spikes are poorly detected; cross-sensor comparison would help.
3. Results are computed on request; no `fault_events` table yet (no history stored).
4. Simulated sensors need 24 complete hours (6 readings per hour) before a verdict.
5. The model is trained on CPCB data; simulated sensors are Delhi-calibrated but still simulated.
6. A high score is an unusual pattern, never proof of hardware damage.

## 9. Later optimization (reminder)
Tune VAE size/beta/latent, a longer or multi-scale window, per-hour-of-day normalization, time-of-day features, a convolutional
or GRU auto-encoder, cross-sensor/neighbour-station consistency checks for drift, per-parameter thresholds, a stored
`fault_events` table with acknowledge/resolve, real labelled faults for evaluation.
