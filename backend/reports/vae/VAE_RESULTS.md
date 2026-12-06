# VAE fault detection - results

Station: CPCB Anand Vihar (real data). Window: 24 hourly readings. Parameters: pm25, pm10, co, no2, temperature.
Windows: train 12547, validation 3224, test 7629 (chronological: 2020-23 / 2024 / 2025-26).

## Parameter selection by correlation (with AQI proxy)

| Parameter | Spearman | Pearson | Dominant share | Selected |
|---|---|---|---|---|
| pm10 | 0.96 | 0.93 | 52.0% | yes |
| pm25 | 0.90 | 0.80 | 34.5% | yes |
| no2 | 0.51 | 0.45 | 4.0% | yes |
| no | 0.47 | 0.48 | 0.0% | not measured by sensor |
| co | 0.43 | 0.45 | 6.8% | yes |
| temperature | -0.43 | -0.44 | 0.0% | yes |
| nh3 | 0.26 | 0.24 | 0.0% | not measured by sensor |
| o3 | -0.18 | -0.14 | 2.4% | not measured by sensor |
| so2 | 0.11 | 0.13 | 0.2% | not measured by sensor |
| humidity | 0.03 | 0.08 | 0.0% | no |

Rule: |Spearman| >= 0.3 with AQI proxy or dominant in >= 5% of hours.

## Clean test data (real)

NORMAL 93.9%, ANOMALY_DETECTED 1.3%, POSSIBLE_SENSOR_FAULT 4.8% of 7629 windows.
Real data. Flags here are false alarms, real pollution episodes or genuine faults in the CPCB file; we cannot tell them apart without ground truth.

## Synthetic fault detection (test windows with injected faults)

| Fault | Detected (any alert) | Flagged POSSIBLE_SENSOR_FAULT | Correct rule fired | VAE alone | VAE AUROC |
|---|---|---|---|---|---|
| stuck | 77.7% | 77.6% | 76.8% | 2.2% | 0.516 |
| spike | 40.7% | 39.7% | 38.2% | 2.6% | 0.692 |
| drift | 6.8% | 5.2% | 1.9% | 2.8% | 0.618 |

SYNTHETIC faults injected into real test windows by this script; they are not real hardware faults.
A high score means 'unusual pattern', not proven hardware damage. Thresholds come from validation data only.