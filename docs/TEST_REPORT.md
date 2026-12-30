# CommutePulse Test Report

Executed after final implementation edits (`2026-12-20`, Windows 11 / Python `3.13.13` / Node `v24.19.0`).

## 1. Backend, Physics, Queue, Wardrop/LP Balancing & Acceptance Suite
Command: `python -m pytest commutepulse\tests -v`
Result: **14 passed in 3.12s** (0 failed, 0 skipped)

- `test_01_and_02_conservation_and_capacity_1000_runs` — **PASSED**: 1,000 random multi-stop routes conserve every passenger (`in == out + onboard + waiting`) and stay within `[0, capacity]`.
- `test_03_boarding_rule_exact` — **PASSED**: `1500 cap / 1100 occ / 300 alight / 900 wait -> room=700, onboard=1500, left_behind=200`.
- `test_04_board_probability` — **PASSED**: `lam=40, H=10, room=420 -> 0.8413`.
- `test_littles_law_station_queue` (`test_littles_law.py`) — **PASSED**: 6,000-minute discrete station simulation confirms `|L - λW| / L < 5%`.
- `test_06_and_07_wardrop_equilibrium_and_cap` — **PASSED**: Equal-cost Wardrop water-filling converges uncapped and enforces safe cap (`B <= 500`).
- `test_08_mnl_choice_model` — **PASSED**: MNL logit probabilities sum to 1.0 and favor low-crowd option.
- `test_09_and_12_safety_stress_and_lock_and_all_busy` — **PASSED**: `FOLLOW_STRESS=1.0` safety caps, `LOCK_MINUTES=10` window lock, and `"ALL OPTIONS BUSY"` fallback verified.
- `test_10_and_11_different_advice_hash_and_damping` — **PASSED**: SHA-256 user assignment stays within `3.5%` of target shares across 1,000 users, invariant across refreshes; damping cuts step swing.
- `test_13_time_split_ml_quantiles` — **PASSED**: Verified disjoint chronological window (`train_end < test_start`) and monotonic `p10 <= p50 <= p90`.
- `test_14_whatsapp_optin_and_daily_limit` — **PASSED**: Enforces opt-in consent, `ALERT_MAX_PER_DAY=3`, `ALERT_MIN_DELTA=0.10`, lock window, and honest `Not Configured` status.
- `test_15_new_api_endpoints_and_honest_labels` — **PASSED**: Verified `GET /api/forecast` (25 five-min points), `GET /api/vehicle/CMRL:Blue/coaches` (no headcount leaks), `POST /api/guidance`, `POST /api/alerts/subscribe`, `GET /api/webhook/whatsapp`, `GET /api/sim/compare`, and `POST/GET /api/reviews` `accuracy_summary`.
- `test_validators_coord_and_timestamp`, `test_physics_separation_and_capacity`, `test_end_to_end_real_data_api` (`test_commutepulse_e2e.py`) — **PASSED**.

## 2. Live Uvicorn HTTP Startup & Endpoint Probe
Verified launching `python -m uvicorn app.main:app --host 127.0.0.1 --port 8019` from `commutepulse\backend`:
- `GET /api/health` -> `200 OK` (`1,876` routes, `4,513` stops, `2,430` MTC GPS fixes)
- `GET /api/forecast?mode=suburban_train` -> `200 OK` (`25` five-minute steps `0..120m`)
- `GET /api/vehicle/CMRL:Blue/coaches?horizon_minutes=15` -> `200 OK` (`4` metro coaches, fill-band + confidence only)
- `POST /api/guidance` (`Tambaram -> Guindy`, `08:30`) -> `200 OK` (`assigned_option_id=CMRL:Blue`, Naive vs Balanced comparison)
- `GET /api/sim/compare` -> `200 OK` (`source=simulated`)

## 3. Frontend TypeScript Build & Vitest Suite
Command: `npm.cmd run build` & `npm.cmd test -- --run` inside `commutepulse\frontend`
- `tsc -b && vite build`: **PASSED** (`✓ built in 9.52s`, 0 TypeScript errors)
- `vitest run`: **PASSED** (`1 passed` — verified home hero, 3-label `Measured / Predicted / Simulated` legend, and screen navigation; API responses mocked in Vitest).
