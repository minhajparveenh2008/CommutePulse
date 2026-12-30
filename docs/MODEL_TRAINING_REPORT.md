# CommutePulse Model Training Report

Generated from `intelligence/training/train_models.py` (`version = v2.2.0`, `2026-12-20T17:23:19+05:30`).

---

## 1. Model A — Stop-Level Passenger Demand Forecasting

- **Actual Training Status**: **`DATA INSUFFICIENT`** (Deployment Status: `blocked`)
- **Dataset Inspected**:
  - `CMRL Media-wise Ridership Report (Apr 2023 – Nov 2026)`: 44 monthly aggregate records
  - `MTC Official Annual Performance (1972-73 – 2025-26)`: 54 annual aggregate records
  - `CMRL 104-Day Hourly Demand Profile`: 24 normalized hourly shares
- **Reason**: None of the publicly accessible Chennai datasets contain timestamped stop-level or vehicle-level passenger-count labels. In accordance with strict scientific honesty, aggregate totals are **never** artificially disaggregated into stop-level training labels, and GPS bus counts are **never** treated as passenger counts.
- **Ready for Deployment?**: **No** (`DATA INSUFFICIENT`). CommutePulse instead uses **Model B (Estimated Crowd-Pressure Index)** combined with **Model C1 & Model C2** below.

---

## 2. Model C1 — MTC Stop Arrival Delay Prediction

1. **Actual Dataset Name**: Reclaim Chennai MTC GTFS-RT `TripUpdates` (`trip_updates` table)
2. **Source URL**: `https://maps.reclaim.city/mapsv2/rt/trip_updates.json`
3. **Downloaded / Imported Records**: `16,614` stop-time updates (from `23,593` raw updates across `1,801` active trips)
4. **Valid Training Records (with non-null `delay_seconds` joined to valid `stops`)**: `15,458`
5. **Date Range**: Real-time snapshot `2026-12-20` (`Asia/Kolkata`)
6. **Target Variable**: `delay_seconds` (clipped to `[-3600, 3600]`)
7. **Feature Variables**: `route_code_hash`, `stop_code_hash`, `stop_sequence`, `hour_ist`, `minute_ist`, `dow`, `lat`, `lon`, `route_prior_delay` (computed strictly on training split)
8. **Train / Validation / Test Split**: Chronological `70%` (`10,820`) / `15%` (`2,319`) / `15%` (`2,319`)
9. **Models Evaluated**: `LightGBM`, `XGBoost`, `HistoricalMean`, `SeasonalNaive`
10. **Actual Training Status**: **`READY FOR DEMONSTRATION`** (Artifact: `intelligence/models/model_c1_delay_v2.2.0.joblib`)
11. **Measured Test Metrics (`n = 2,319`)**:

| Algorithm | Val MAE (s) | Test MAE (s) | Test RMSE (s) | Test R² |
| :--- | :---: | :---: | :---: | :---: |
| **SeasonalNaive (Selected by lowest Val MAE)** | **331.817** | **415.166** | **571.685** | **0.2480** |
| LightGBM | 333.355 | 426.190 | 579.236 | 0.2280 |
| XGBoost | 338.019 | 425.925 | 578.992 | 0.2287 |
| HistoricalMean (Baseline) | 433.495 | 478.499 | 667.253 | -0.0244 |

12. **Limitations**: Trained on a single initial snapshot window (`15,458` rows); continuous background polling builds multi-day temporal depth over time so gradient boosted trees can capture day-of-week & multi-hour drift beyond `SeasonalNaive`.
13. **Ready for Deployment?**: **Yes (`READY FOR DEMONSTRATION`)**.

---

## 3. Model C2 — Chennai Road-Segment Bus Speed Prediction

1. **Actual Dataset Name**: Reclaim Chennai Observed Bus Speeds (`traffic_observations` table)
2. **Source URL**: `https://api.reclaim.city/traffic/v1/chennai/speeds?limit=500`
3. **Downloaded / Valid Records**: `500` unique Chennai road segments (out of `10,982` catalogued segments)
4. **Date Range**: Live last-60-minute window + 7-day typical baseline (`2026-12-20`)
5. **Target Variable**: `speed_kmph_now`
6. **Feature Variables**: `length_m`, `free_flow_kmph`, `speed_kmph_typical`, `buses_last_hour`, `lat`, `lon` (`congestion` intentionally excluded to avoid target leakage)
7. **Train / Validation / Test Split**: Ordered `70%` (`350`) / `15%` (`75`) / `15%` (`75`)
8. **Models Evaluated**: `LightGBM`, `XGBoost`, `HistoricalMean`, `TypicalSpeedBaseline`
9. **Actual Training Status**: **`READY FOR DEMONSTRATION`** (Artifact: `intelligence/models/model_c2_speed_v2.2.0.joblib`)
10. **Measured Test Metrics (`n = 75`)**:

| Algorithm | Val MAE (km/h) | Test MAE (km/h) | Test RMSE (km/h) | Test R² |
| :--- | :---: | :---: | :---: | :---: |
| **XGBoost (Selected by lowest Val MAE)** | **2.744** | 4.161 | 5.903 | 0.2807 |
| LightGBM | 2.781 | **4.117** | **5.437** | **0.3898** |
| TypicalSpeedBaseline | 4.948 | 4.952 | 7.156 | -0.0570 |
| HistoricalMean | 4.838 | 5.478 | 7.195 | -0.0686 |

11. **Limitations**: Both LightGBM and XGBoost substantially outperform baselines (`MAE ~4.1` vs `5.0–5.5 km/h`), though 500 segments is a partial sample of the 10,982 Chennai road segments.
12. **Ready for Deployment?**: **Yes (`READY FOR DEMONSTRATION`)**.

---

## 4. Simulated LightGBM Quantile Arrival Rate Model (`p10 / p50 / p90`)

Because real Chennai stop-level passenger counts are unavailable (Model A = `DATA INSUFFICIENT`), CommutePulse trains a dedicated 3-quantile LightGBM arrival-rate predictor (`intelligence/predict/train.py`) strictly tagged **`source = "simulated"`** to supply `occ_p10 / occ_p50 / occ_p90` uncertainty bands for the 5-minute forecast slider:

- **Artifact**: `intelligence/models/lgbm_quantile_lambda.joblib` (`quantile_eval_report.json`)
- **Chronological Split (No Shuffle)**:
  - Train Period (`n = 12,096`): `2026-11-25 00:00:00+05:30 -> 2026-12-10 17:45:00+05:30`
  - Test Period (`n = 4,032`): `2026-12-10 18:00:00+05:30 -> 2026-12-15 23:45:00+05:30`
- **Measured Simulated Test Metrics**:
  - Median (`p50`) MAE: **`1.569 pax/min`**
  - Crowd Level Classification Accuracy: **`98.71%`** (simulated benchmark — **not** claimed as live Chennai passenger-count accuracy)
  - 80% Quantile Interval (`p10–p90`) Coverage: **`75.25%`**
