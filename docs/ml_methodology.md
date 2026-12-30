# CommutePulse Machine Learning Methodology

## 1. Objective & Horizons
Predict future passenger demand at the `(route_id, stop_id)` level across horizons **15, 30, 60, and 120 minutes**, with `T+0` representing current observed/estimated state.

## 2. Leakage-Free Feature Engineering
All lag and rolling-window features are computed strictly from past observations (`shift(1)`, `shift(2)`, `shift(4)`, rolling mean/std over prior 4 intervals) grouped by `(route_id, stop_id)` in chronological order. No future targets or future timestamps are used as input features.

## 3. Chronological Evaluation Protocol
- Dataset: `41,416` synthetic 15-minute Chennai demonstration observations across 5 corridors (`MRTS-1`, `MRTS-VEL`, `CMRL-BLUE`, `MTC-21G`, `MTC-29C`).
- Splits: Strict chronological timestamp split (**70% Train / 15% Validation / 15% Test** — never randomly shuffled).
- Models compared:
  1. **LightGBM (`LGBMRegressor`)**
  2. **XGBoost (`XGBRegressor`)**
  3. **Historical / Seasonal Baseline** (train-split mean grouped by `route_id, stop_id, hour, weekend_indicator`)

## 4. Measured Synthetic Demonstration Results (`v1.1.0`)
> **Important**: These metrics reflect evaluation on clearly labeled synthetic demonstration data (`24,800` horizon-test samples) and are NOT real-world citywide Chennai accuracy claims.

| Model | Val MAE | Test MAE | Test RMSE | Test R² | Test Safe MAPE (≥5 pax) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **XGBoost (Selected)** | **19.516** | 17.013 | **29.180** | **0.9674** | 22.58% |
| **LightGBM** | 19.668 | **16.924** | 29.247 | 0.9673 | **21.87%** |
| **HistoricalBaseline** | 53.596 | 36.479 | 71.716 | 0.8033 | 39.54% |

Model selection chooses the winner strictly by lowest **chronological validation MAE** (selecting `XGBoost` on `v1.1.0`).

## 5. Calibrated Uncertainty
Prediction intervals `[low, high]` are derived from empirical **5th and 95th percentile validation residuals** per horizon (`q05`, `q95`), avoiding arbitrary uncalibrated confidence scores.

## 6. Physics-Based Accumulation Hybrid
ML demand outputs feed the discrete-time queue & occupancy equations:
- Waiting queue: `P(t+1) = max(0, P(t) + A(t) - B(t) - L(t))`
- Onboard count: `V(t+1) = clip(V(t) + Boarding(t) - Alighting(t), 0, Capacity)`
- Occupancy %: `(V(t) / Capacity) * 100`

## 7. Controlled Retraining & Rollback Gate
- Retraining waits until `RETRAIN_MIN_OBSERVATIONS` (default `25`) new verified observations accumulate (unless explicitly overridden by admin for demonstration).
- A candidate model replaces the deployed model **only** when `candidate_val_mae <= incumbent_val_mae * 1.005`; otherwise it is marked `rejected` and the previous deployed version remains active.
