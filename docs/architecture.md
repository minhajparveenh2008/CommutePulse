# CommutePulse Architecture

## Overview
CommutePulse is a 100% software-only predictive crowd intelligence prototype for Chennai public transportation (**MTC City Buses**, **MRTS/Suburban Electric Trains**, and **CMRL Metro**). It combines supervised ML demand forecasting, physics-based queue accumulation, capacity-throttled Load Guard routing, and controlled retraining without requiring onboard crowd-sensing hardware.

## Layered Architecture

1. **Data Sources & Adapters (`backend/app/data/`)**
   - **Synthetic Demonstration Dataset (`generate_dataset.py`)**: 14-day, 15-minute resolution multi-modal Chennai demand series with reproducible seeds (`seed=42`), morning/evening peaks, weekend/holiday drops, rainfall, traffic, headway, and Chepauk stadium event patterns.
   - **Weather Adapter (`Open-Meteo` / optional `OpenWeather`)**: Queries live Chennai weather without requiring an API key, caches for 10 minutes, and falls back deterministically offline.
   - **Traffic Adapter (`TomTom` optional / local curve fallback)**: Estimates congestion index by hour, rain, and event simulation.
   - **GTFS / GTFS-RT Adapter**: Modular schedule/realtime wrapper currently serving the seeded Chennai demo network (`Synthetic GTFS Demo`).

2. **ML + Physics Hybrid Engine (`backend/app/ml/`)**
   - **Supervised ML (`pipeline.py`)**: Chronological 70% train / 15% validation / 15% test split across horizons `15, 30, 60, 120` minutes comparing **LightGBM**, **XGBoost**, and **HistoricalBaseline** using strictly causal past-only lags (`lag_0, lag_1, lag_2, lag_4, roll_mean_4, roll_std_4`).
   - **Calibrated Uncertainty**: Uses empirical 5th–95th percentile validation residuals rather than arbitrary confidence percentages.
   - **Physics Accumulation (`physics.py`)**:
     - Waiting queue: `P(t+1) = max(0, P(t) + A(t) - B(t) - L(t))`
     - Onboard occupancy: `V(t+1) = clip(V(t) + Boarding(t) - Alighting(t), 0, Capacity)`
     - Occupancy %: `(V(t) / Capacity) * 100`
     - Keeps waiting queue `P(t)` strictly separate from onboard `V(t)` and enforces capacity bounds.

3. **Smart Decision Router & Load Guard (`backend/app/recommendations/engine.py`)**
   - Evaluates routes & departure offsets using the configurable weighted objective:
     `J = w1(T) + w2(C) + w3(R) + w4(N)`
   - **Load Guard (Braess's Paradox / Herd Overcrowding Prevention)**: Excludes alternate route suggestions whose predicted occupancy exceeds `load_guard_max_occupancy_pct` (default `65%`).
   - **Stability Hysteresis**: Preserves the incumbent recommendation when `ΔJ < 0.03` to prevent flickering.

4. **Storage Layer (`backend/app/models/entities.py`)**
   - SQLite via SQLAlchemy 2.0 (configured so PostgreSQL/PostGIS can be swapped via `DATABASE_URL`).
   - Tables: `routes`, `stops`, `vehicles`, `passenger_observations`, `rejected_observations`, `historical_demand`, `user_feedback`, `predictions`, `model_versions`, `model_metrics`, `alerts`, `notification_preferences`, `dataset_sources`, `training_runs`.

5. **Frontend (`frontend/src/`)**
   - React + TypeScript + Vite + Tailwind CSS + Leaflet/OpenStreetMap + Recharts.
   - 5 Figma-matched commuter screens (**Recommendation**, **Crowd Map**, **Coach X-Ray**, **User Review**, **Alerts**) plus **Model Lab**.

## Privacy & Security Safeguards (and Limitations)
- **Zero biometric / camera / MAC-address tracking**: No PII, phone numbers, or commuter identities are stored in SQLite.
- **Input validation & anti-spam**: Pydantic schema validation, comment sanitization, 30-second duplicate check-in throttle, and per-IP rate limiting on write endpoints.
- **Admin gate**: Controlled retraining (`POST /api/model/train`) requires `X-Admin-Key`.
- **Honest compliance note**: Avoiding hardware sensors reduces surveillance risk, but full **DPDP Act** compliance in production would additionally require formal consent flows, retention schedules, encrypted storage, and operator data-processing agreements.
