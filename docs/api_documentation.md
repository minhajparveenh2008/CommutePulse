# CommutePulse REST API Documentation

Base URL (local): `http://127.0.0.1:8000` (Swagger UI: `/docs`). Every live/forecast response includes `timestamp`, `last_updated`, `freshness_status`, `source`, and `data_type`.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health, DB counts (`routes`, `stops`, `tracked_mtc_buses`), active scenario |
| `GET` | `/api/data-sources` / `/api/data-sources/status` | Full source availability & freshness matrix (`LIVE`, `CACHED`, `HISTORICAL`, `UNAVAILABLE`) |
| `POST` | `/api/data-sources/refresh` | Manually trigger live fetch of MTC GTFS-RT, Open-Meteo, and Traffic APIs |
| `GET` | `/api/routes` | Real Chennai GTFS routes (`?mode=`, `?q=`, `?limit=`) |
| `GET` | `/api/stops` | Real Chennai GTFS stops (`?route_uid=`, `?mode=`, `?q=`, `?limit=`) |
| `GET` | `/api/vehicles/live` | Real live MTC GPS bus positions (`?route=`, `?limit=`) |
| `GET` | `/api/vehicles/{vehicle_id}` | Metadata + latest GPS fix for a specific MTC vehicle |
| `GET` | `/api/departures` | Combined live `TripUpdates` arrivals/delays and scheduled GTFS `StopTimes` (`?stop=`) |
| `GET` | `/api/crowd/predict` | Stop-level Estimated Crowd-Pressure Index & Physics state (`T+0, +15, +30, +60, +120`) |
| `GET` | `/api/crowd/heatmap` | Chennai hub stops (up to 60 hubs) + GTFS `route_shapes` at 5-min step `horizon_minutes` (`0..120`) |
| `GET` | `/api/crowd/timeline` | 5-horizon trajectory (`Now`, `+15m`, `+30m`, `+60m`, `+120m`) |
| `GET` | `/api/forecast` | Full 5-min forecast grid (`0..120`, 25 steps) returning `occ_p10`, `occ_p50`, `occ_p90`, `board_prob`, `level`, `confidence`, `source` |
| `GET` | `/api/coach/{vehicle_id}` / `/api/vehicle/{vehicle_id}/coaches` | Coach / Bus Zone fill-band & `confidence` schematic (explicitly omits fabricated coach headcounts) |
| `POST` | `/api/recommendations` / `/api/guidance` | Multi-modal `J` + Kalman review fusion + Wardrop/SciPy LP Load Balancer (`FOLLOW_STRESS=1.0`, SHA-256 `user_id` bucket, hysteresis, lock window) + Naive vs Balanced comparison |
| `GET` / `POST` | `/api/reviews` | Ordinal commuter crowd check-ins (`low|moderate|high|very_high`) + `accuracy_feedback` (`lower|as_predicted|higher`) + `coach_note` + live `accuracy_summary` |
| `GET` | `/api/alerts` | Active Greater Chennai Traffic Police diversions + surge/reminder alerts |
| `POST` | `/api/alerts/preferences` | Persist notification toggles & morning/evening departure windows |
| `POST` | `/api/alerts/subscribe` | Store explicit WhatsApp opt-in consent + SHA-256 hashed phone (`ALERT_MAX_PER_DAY=3`) |
| `GET` / `POST` | `/api/webhook/whatsapp` | Meta WhatsApp Cloud API verification challenge & webhook receiver (`Not Configured` when credentials unset) |
| `GET` | `/api/sim/compare` | Section 21 worked scenario + 100-seed Naive vs Balanced Monte Carlo table + Quantile LightGBM report (`source='simulated'`) |
| `GET` | `/api/model/status` | Database record counts & task statuses (`DATA INSUFFICIENT` vs `READY FOR DEMONSTRATION`) |
| `GET` | `/api/model/metrics` | Chronological evaluation metrics & full training JSON report |
| `GET` | `/api/model/versions` | Version registry across `model_a_demand`, `model_c1_delay`, `model_c2_speed` |
| `GET` | `/api/model/training-runs` | Training & label-audit execution log |
| `POST` | `/api/model/train` | Admin-protected (`X-Admin-Key`) retraining & label audit trigger |
| `POST` | `/api/simulator/scenario` | Switch scenario (`normal`, `heavy_rain`, `chepauk_cricket`, `service_delay`) |
