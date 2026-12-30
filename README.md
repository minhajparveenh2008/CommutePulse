# CommutePulse — Real-Time Chennai Public Transportation Intelligence

**Team WayFinders** · CMR Hackfest 4.0 · Problem Statement No. 41

CommutePulse is a **software-only, live-data-driven** transit intelligence prototype for **Chennai, Tamil Nadu** covering **MTC City Buses**, **Chennai Metro (CMRL)**, and **Southern Railway Suburban & MRTS**. It combines live GTFS-Realtime bus GPS & arrival delays, real Chennai road-segment speeds, Greater Chennai Traffic Police diversion alerts, Open-Meteo weather, official CMRL & MTC historical datasets, physics-based queue/occupancy equations, and a configurable **Load Guard** router.

---

## Project Layout

```text
commutepulse/
├── backend/                   # FastAPI + SQLAlchemy (21 tables, SQLite)
├── frontend/                  # React + TypeScript + Vite + Tailwind + Leaflet + Recharts
├── data/
│   ├── raw/                   # Downloaded real Chennai GTFS, RT, Traffic, CMRL PDF, SR HTML, Weather
│   ├── processed/             # GTFS import summaries
│   └── historical/            # CMRL 104d hourly profile & monthly/annual summaries
├── data_pipeline/             # Collectors, GTFS/historical parsers, geo/time validators, scheduler
├── intelligence/              # ML training (Model C1/C2 + Model A label audit), Model B, Physics, Load Guard
├── tests/                     # Backend, physics, validator, and E2E API test suite
├── docs/                      # DATA_SOURCE_AUDIT.md, DATA_DICTIONARY.md, MODEL_TRAINING_REPORT.md, API_DOCUMENTATION.md, TEST_REPORT.md
└── .env.example               # Configurable polling intervals, thresholds, optional WhatsApp keys
```

---

## Windows PowerShell Setup & Run Guide

### 1. Initialize & Refresh Real Chennai Data + Train Models
```powershell
cd commutepulse
Copy-Item .env.example .env -ErrorAction SilentlyContinue
python -m pip install -r backend\requirements.txt

# Fetch live Chennai GTFS-RT, Traffic, Police Alerts & Open-Meteo + import GTFS into SQLite
cd backend
python -m app.database.init_db
cd ..

# Run real-data label audit & Delay/Speed ML + simulated LightGBM quantile models (p10/p50/p90)
python intelligence\training\train_models.py
python intelligence\predict\train.py
python -m intelligence.sim.compare
```

### 2. Launch FastAPI Backend (Terminal 1)
```powershell
cd commutepulse\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
API docs: `http://127.0.0.1:8000/docs`

### 3. Launch React Frontend (Terminal 2)
```powershell
cd commutepulse\frontend
npm.cmd install
npm.cmd run dev
```
Open `http://localhost:5173`.

---

## Verified Tests

```powershell
# Backend + Physics + Real-Data E2E API tests
python -m pytest commutepulse\tests -v

# Frontend TypeScript build + Vitest
cd commutepulse\frontend
npm.cmd run build
npm.cmd test
```

See [DATA_SOURCE_AUDIT.md](docs/DATA_SOURCE_AUDIT.md) and [MODEL_TRAINING_REPORT.md](docs/MODEL_TRAINING_REPORT.md) for full provenance and measured metrics.
