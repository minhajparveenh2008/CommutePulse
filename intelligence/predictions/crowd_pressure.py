from __future__ import annotations
from datetime import datetime
import json
from pathlib import Path
import joblib
import numpy as np
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, get_settings
from app.models.entities import (
    EventObservation,
    PassengerFeedback,
    RidershipObservation,
    Route,
    Stop,
    TrafficObservation,
    Trip,
    TripUpdateRecord,
    VehicleObservation,
    WeatherObservation,
)
from data_pipeline.validators.geo_time import IST
from intelligence.predictions.service_load import typical_stop_load_pct

MODELS_DIR = BASE_DIR / "intelligence" / "models"


def classify_crowd_level(pressure_or_occ: float) -> str:
    s = get_settings()
    if pressure_or_occ >= s.crowd_threshold_very_high:
        return "very_high"
    if pressure_or_occ >= s.crowd_threshold_high:
        return "high"
    if pressure_or_occ >= s.crowd_threshold_moderate:
        return "moderate"
    return "low"


_MODEL_CACHE: dict[str, tuple[float, dict | None, dict | None]] = {}


def _load_latest_c_models() -> tuple[dict | None, dict | None]:
    c1_files = sorted(MODELS_DIR.glob("model_c1_delay_*.joblib"))
    c2_files = sorted(MODELS_DIR.glob("model_c2_speed_*.joblib"))
    key = f"{c1_files[-1].name if c1_files else ''}|{c2_files[-1].name if c2_files else ''}"
    cached = _MODEL_CACHE.get(key)
    if cached is not None:
        return cached[1], cached[2]
    c1 = joblib.load(c1_files[-1]) if c1_files else None
    c2 = joblib.load(c2_files[-1]) if c2_files else None
    _MODEL_CACHE.clear()
    _MODEL_CACHE[key] = (0.0, c1, c2)
    return c1, c2


def estimate_crowd_pressure(
    db: Session,
    route: Route,
    stop: Stop,
    horizon_minutes: int,
    scenario: str = "normal",
    target_hour_ist: int | None = None,
) -> dict:
    """
    Model B (Estimated Crowd-Pressure Index 0-100) + Model C1 (Delay) + Model C2 (Speed).
    Always clearly labeled ESTIMATED (or SIMULATED when scenario != 'normal').
    """
    now_ist = datetime.now(IST)
    hour_ist = target_hour_ist if target_hour_ist is not None else ((now_ist.hour + (horizon_minutes // 60)) % 24)

    # 1. Real CMRL 104-day empirical hourly demand profile (0..11.5% hourly share -> normalized 0..1)
    profile_rows = db.scalars(
        select(RidershipObservation).where(RidershipObservation.granularity == "hourly_profile")
    ).all()
    hr_shares = {}
    for pr in profile_rows:
        try:
            hr = int(pr.period_label.split("_")[1])
            hr_shares[hr] = float(pr.passenger_count)
        except Exception:
            pass
    max_share = max(hr_shares.values()) if hr_shares else 11.47
    hourly_norm = (hr_shares.get(hour_ist, 4.5) / max_share) if hr_shares else (0.85 if hour_ist in (8, 9, 18, 19) else 0.45)

    # 2. Real Live Weather (Open-Meteo)
    latest_weather = db.scalar(select(WeatherObservation).order_by(WeatherObservation.id.desc()))
    rain_mm = float(latest_weather.rainfall_mm) if latest_weather else 0.0
    temp_c = float(latest_weather.temperature_c) if latest_weather else 30.0
    weather_cond = latest_weather.condition if latest_weather else "clear"
    weather_freshness = latest_weather.freshness_status if latest_weather else "UNAVAILABLE"
    weather_ts = latest_weather.source_timestamp.isoformat() if latest_weather else None

    # 3. Real Traffic Speeds & Congestion near stop or citywide median
    traffic_rows = db.scalars(select(TrafficObservation).order_by(TrafficObservation.id.desc()).limit(250)).all()
    avg_congestion = 0.42
    avg_speed = 20.0
    traffic_freshness = "UNAVAILABLE"
    traffic_ts = None
    if traffic_rows:
        traffic_freshness = traffic_rows[0].freshness_status
        traffic_ts = traffic_rows[0].source_timestamp.isoformat()
        # Find nearest segments within ~2km if coords available
        near = [
            t for t in traffic_rows
            if t.latitude is not None and t.longitude is not None
            and abs(t.latitude - stop.latitude) < 0.02 and abs(t.longitude - stop.longitude) < 0.02
        ]
        pool = near if near else traffic_rows
        avg_congestion = float(np.mean([t.congestion for t in pool]))
        avg_speed = float(np.mean([t.speed_kmph_now for t in pool]))

    # 4. Real Live Bus Delay / Bunching (MTC GTFS-RT TripUpdates & VehicleObservations)
    avg_delay_sec = 0.0
    active_buses = 0
    rt_freshness = "HISTORICAL"
    rt_ts = None
    if route.transport_mode == "bus":
        tu_delays = db.scalars(
            select(TripUpdateRecord.delay_seconds)
            .where(TripUpdateRecord.route_uid == route.route_uid, TripUpdateRecord.delay_seconds.is_not(None))
            .order_by(TripUpdateRecord.id.desc())
            .limit(40)
        ).all()
        if tu_delays:
            avg_delay_sec = float(np.mean(tu_delays))
            rt_freshness = "LIVE"
        active_buses = (
            db.scalar(
                select(func.count(func.distinct(VehicleObservation.vehicle_uid))).where(
                    VehicleObservation.route_uid == route.route_uid
                )
            )
            or 0
        )
        latest_vobs = db.scalar(
            select(VehicleObservation.source_timestamp)
            .where(VehicleObservation.route_uid == route.route_uid)
            .order_by(VehicleObservation.id.desc())
        )
        if latest_vobs:
            rt_ts = latest_vobs.isoformat()
            rt_freshness = "LIVE"

    # 5. Police Traffic Diversions affecting this route
    active_events = db.scalars(select(EventObservation).where(EventObservation.status == "active")).all()
    route_diversion_penalty = 0.0
    diversion_notes = []
    for ev in active_events:
        try:
            affected = json.loads(ev.affected_routes_json or "[]")
        except Exception:
            affected = []
        if route.short_name in affected or (
            ev.latitude is not None and ev.longitude is not None
            and abs(ev.latitude - stop.latitude) < 0.015 and abs(ev.longitude - stop.longitude) < 0.015
        ):
            route_diversion_penalty += 12.0 * ev.severity
            diversion_notes.append(ev.title)

    # 6. Live Commuter Ordinal Feedback (kept strictly ordinal; shifts index gently)
    fb_rows = db.scalars(
        select(PassengerFeedback)
        .where(PassengerFeedback.route_uid == route.route_uid)
        .order_by(PassengerFeedback.id.desc())
        .limit(10)
    ).all()
    fb_score_map = {"low": -8.0, "moderate": 0.0, "high": 9.0, "very_high": 16.0}
    fb_adj = float(np.mean([fb_score_map.get(f.crowd_rating, 0.0) for f in fb_rows])) if fb_rows else 0.0

    # 7. Scheduled service frequency proxy from GTFS trips (corridor-aware for SRR per-train GTFS)
    trip_cnt = db.scalar(select(func.count(Trip.id)).where(Trip.route_uid == route.route_uid)) or 1
    if route.transport_mode == "suburban_train" and trip_cnt <= 2:
        # Southern Railway GTFS models each train number as a separate route_id; corridor headway ~10-12m
        headway_est = 11.0
    elif route.transport_mode == "metro":
        headway_est = max(5.0, min(15.0, (18.0 * 60.0) / max(1, trip_cnt)))
    else:
        headway_est = max(5.0, min(28.0, (18.0 * 60.0) / max(1, trip_cnt)))

    # 8. Trained Model C1 (delay) & C2 (speed) enrichment
    c1_bundle, c2_bundle = _load_latest_c_models()
    model_version = c1_bundle["version"] if c1_bundle else "heuristic-v1"
    pred_delay = avg_delay_sec
    pred_speed = avg_speed

    if c1_bundle and route.transport_mode == "bus" and avg_delay_sec == 0.0:
        pred_delay = float(c1_bundle["route_prior"].get(route.route_uid, c1_bundle["global_mean"]))

    # 9. Scenario Simulator adjustments (NEVER modifies DB observations)
    sim_label = None
    sim_boost = 0.0
    if scenario == "heavy_rain":
        rain_mm = max(rain_mm, 22.0)
        weather_cond = "heavy_rain"
        sim_boost = 18.0 if route.transport_mode in ("metro", "suburban_train") else 14.0
        pred_delay += 240.0
        pred_speed = max(8.0, pred_speed * 0.72)
        sim_label = "SIMULATED (Heavy Rainfall)"
    elif scenario == "chepauk_cricket":
        near_chepauk = any(k in stop.name.lower() for k in ("chepauk", "beach", "triplicane", "central", "guindy", "anna"))
        sim_boost = 28.0 if near_chepauk else 12.0
        pred_delay += 180.0
        sim_label = "SIMULATED (Chepauk Cricket Event)"
    elif scenario == "service_delay":
        sim_boost = 20.0
        pred_delay += 420.0
        headway_est *= 1.45
        sim_label = "SIMULATED (Unexpected Service Delay)"

    # Horizon ripple: bunching & queue accumulation grow slightly over +15..+60m during peak/rain
    horizon_factor = 1.0 + (0.04 * (horizon_minutes / 30.0) if hourly_norm > 0.65 or sim_boost > 0 else -0.02 * (horizon_minutes / 60.0))

    # Composite Estimated Crowd-Pressure Index (0-100)
    when = now_ist.replace(hour=hour_ist)
    raw_pressure = (
        typical_stop_load_pct(db, route.transport_mode, stop, when, rain_mm)
        + 20.0 * (avg_congestion - 0.42 if route.transport_mode == "bus" else 0.0)  # 0.42 = usual city congestion
        + min(8.0, max(0.0, abs(pred_delay) / 60.0 * 0.8))
        + route_diversion_penalty
        + fb_adj
        + sim_boost
    ) * horizon_factor

    pressure_index = round(float(np.clip(raw_pressure, 5.0, 99.0)), 1)
    level = classify_crowd_level(pressure_index)

    measurement_type = "simulated" if sim_label else "estimated"
    freshness = "SIMULATED" if sim_label else ("LIVE" if rt_freshness == "LIVE" else "ESTIMATED")

    stale_warnings = []
    if route.transport_mode != "bus":
        stale_warnings.append(
            f"No public live vehicle GPS/occupancy API exists for {route.transport_mode}; using GTFS schedule + empirical profile ({measurement_type.upper()})."
        )
    if weather_freshness != "LIVE" and not sim_label:
        stale_warnings.append(f"Weather source status is {weather_freshness}.")
    if traffic_freshness not in ("LIVE", "CACHED"):
        stale_warnings.append(f"Traffic speed feed status is {traffic_freshness}.")

    return {
        "route_uid": route.route_uid,
        "route_short_name": route.short_name,
        "route_long_name": route.long_name,
        "stop_uid": stop.stop_uid,
        "stop_name": stop.name,
        "transport_mode": route.transport_mode,
        "horizon_minutes": horizon_minutes,
        "crowd_pressure_index": pressure_index,
        "crowd_level": level,
        "predicted_delay_seconds": round(pred_delay, 1),
        "predicted_speed_kmph": round(pred_speed, 1),
        "estimated_headway_min": round(headway_est, 1),
        "active_live_buses": active_buses,
        "assumed_vehicle_capacity": route.assumed_capacity or 65,
        "capacity_basis": route.capacity_basis,
        "measurement_type": measurement_type,
        "freshness_status": freshness,
        "data_type": sim_label or "ESTIMATED (No public passenger-count feed)",
        "confidence": round(0.76 if rt_freshness == "LIVE" else 0.58, 2),
        "model_version": model_version,
        "last_updated": rt_ts or traffic_ts or weather_ts or now_ist.isoformat(),
        "stale_warnings": stale_warnings,
        "factors": {
            "cmrl_hourly_norm": round(hourly_norm, 3),
            "road_congestion": round(avg_congestion, 3),
            "rainfall_mm": rain_mm,
            "weather_condition": weather_cond,
            "diversion_alerts": diversion_notes,
            "commuter_feedback_count": len(fb_rows),
        },
        "explanation": (
            f"Estimated Crowd-Pressure Index {pressure_index:.1f}/100 ({level}) from the usual load at this hour "
            f"({hourly_norm*100:.0f}% of peak demand), road congestion ({avg_congestion*100:.0f}%), "
            f"rain ({rain_mm:.1f}mm), avg delay ({pred_delay:.0f}s), and {len(fb_rows)} rider check-in(s)."
        ),
    }
