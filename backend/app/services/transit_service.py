from __future__ import annotations
from datetime import datetime, timedelta
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Route, RouteShape, Stop, StopTime, Trip, Vehicle
from app.services.simulation_service import simulation_state
from data_pipeline.collectors.reclaim_extras import get_chennai_live_weather, get_reclaim_bus_intelligence
from data_pipeline.validators.geo_time import IST
from intelligence.config import settings as cp_settings
from intelligence.physics.accumulation import propagate_queue_and_occupancy
from intelligence.physics.queue import board_probability
from intelligence.predict.demand import predict_lambda
from intelligence.predictions.crowd_pressure import classify_crowd_level, estimate_crowd_pressure


# Expanded 40+ Chennai hub stops across North, Central, South, and OMR/IT corridors
CURATED_HUB_KEYWORDS = [
    "Tambaram",
    "Chromepet",
    "Pallavaram",
    "Guindy",
    "Saidapet",
    "Chennai Central",
    "Central",
    "Egmore",
    "Beach",
    "Velachery",
    "Taramani",
    "Thiruvanmiyur",
    "Perungudi",
    "Sholinganallur",
    "Chepauk",
    "Alandur",
    "St. Thomas Mount",
    "T.Nagar",
    "T. Nagar",
    "Airport",
    "Koyambedu",
    "Anna Nagar",
    "Vadapalani",
    "Ashok Nagar",
    "Porur",
    "Adyar",
    "Mylapore",
    "Perambur",
    "Ambattur",
    "Avadi",
    "Broadway",
    "Royapuram",
    "Washermanpet",
    "Kilpauk",
    "Vandalur",
]

POPULAR_MTC_ROUTES = [
    "21G", "29C", "102", "570", "12G", "47A", "70", "500", "18A", "27B",
    "23C", "19B", "11G", "91", "15B", "40A", "147A", "M70", "11H", "5E",
]


def _color_for_occ(occ_frac: float) -> str:
    if occ_frac < cp_settings.COLOR_GREEN_MAX:
        return "green"
    if occ_frac <= cp_settings.COLOR_ORANGE_MAX:
        return "orange"
    return "red"


def build_live_heatmap(db: Session, horizon_minutes: int, mode: str | None = None) -> dict:
    now_ist = datetime.now(IST)
    scenario = simulation_state.scenario

    all_stops = []
    for kw in CURATED_HUB_KEYWORDS:
        q = select(Stop).where(Stop.name.ilike(f"%{kw}%"))
        if mode and mode != "all":
            q = q.where(Stop.transport_mode == mode)
        all_stops.extend(db.scalars(q.limit(3)).all())

    seen = set()
    hub_stops = []
    for s in all_stops:
        if s.stop_uid not in seen:
            seen.add(s.stop_uid)
            hub_stops.append(s)
        if len(hub_stops) >= 60:
            break

    stop_points = []
    for st in hub_stops:
        st_row = db.scalar(select(StopTime).where(StopTime.stop_uid == st.stop_uid).limit(1))
        route = None
        if st_row:
            tr = db.scalar(select(Trip).where(Trip.trip_uid == st_row.trip_uid))
            if tr:
                route = db.scalar(select(Route).where(Route.route_uid == tr.route_uid))
        if route is None:
            route = db.scalar(select(Route).where(Route.transport_mode == st.transport_mode).limit(1))
        if route is None:
            continue

        cp = estimate_crowd_pressure(db, route, st, horizon_minutes=horizon_minutes, scenario=scenario)
        phys = propagate_queue_and_occupancy(
            crowd_pressure_index=cp["crowd_pressure_index"],
            assumed_capacity=cp["assumed_vehicle_capacity"],
            capacity_basis=cp["capacity_basis"],
            headway_min=cp["estimated_headway_min"],
            horizon_minutes=horizon_minutes,
            rain_mm=cp["factors"]["rainfall_mm"],
        )
        lam = predict_lambda(
            stop_uid=st.stop_uid,
            route_uid=route.route_uid,
            mode=route.transport_mode,
            ts=now_ist + timedelta(minutes=horizon_minutes),
            rain_mm=cp["factors"]["rainfall_mm"],
            event_flag=1 if scenario == "chepauk_cricket" else 0,
            delay_min=max(0.0, cp["predicted_delay_seconds"] / 60.0),
            base_lam_hint=(cp["assumed_vehicle_capacity"] * (cp["crowd_pressure_index"] / 100.0)) / max(5.0, cp["estimated_headway_min"]),
        )
        cap = max(1, cp["assumed_vehicle_capacity"])
        occ_p50 = round(phys.estimated_occupancy_pct / 100.0, 3)
        occ_p10 = round(max(0.05, occ_p50 * (lam["low"] / max(0.1, lam["median"]))), 3)
        occ_p90 = round(min(1.0, occ_p50 * (lam["high"] / max(0.1, lam["median"]))), 3)
        room = max(0.0, cap * (1.0 - occ_p50 * 0.85))
        b_prob = board_probability(lam["median"], cp["estimated_headway_min"], room, phys.waiting_passengers_p)

        stop_points.append(
            {
                "stop_uid": st.stop_uid,
                "stop_name": st.name,
                "route_uid": route.route_uid,
                "route_short_name": route.short_name,
                "route_long_name": route.long_name,
                "transport_mode": route.transport_mode,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "crowd_pressure_index": cp["crowd_pressure_index"],
                "estimated_occupancy_pct": phys.estimated_occupancy_pct,
                "occ_p10": occ_p10,
                "occ_p50": occ_p50,
                "occ_p90": occ_p90,
                "board_prob": b_prob,
                "waiting_passengers_p": phys.waiting_passengers_p,
                "crowd_level": cp["crowd_level"],
                "map_color": _color_for_occ(occ_p50),
                "predicted_delay_seconds": cp["predicted_delay_seconds"],
                "measurement_type": cp["measurement_type"],
                "freshness_status": cp["freshness_status"],
                "confidence": cp["confidence"],
                "last_updated": cp["last_updated"],
            }
        )

    # Real GTFS route shape lines for 25+ Chennai Metro, Suburban MRTS, and MTC corridors
    shape_routes_q = select(Route)
    if mode and mode != "all":
        shape_routes_q = shape_routes_q.where(Route.transport_mode == mode)
    sample_routes = []
    for r in db.scalars(shape_routes_q.where(Route.transport_mode.in_(["metro", "suburban_train"])).limit(14)).all():
        sample_routes.append(r)
    for r in db.scalars(
        shape_routes_q.where(Route.transport_mode == "bus", Route.short_name.in_(POPULAR_MTC_ROUTES)).limit(20)
    ).all():
        sample_routes.append(r)

    shapes = []
    for rt in sample_routes:
        pts = db.scalars(
            select(RouteShape)
            .where(RouteShape.route_uid == rt.route_uid)
            .order_by(RouteShape.shape_uid, RouteShape.pt_sequence)
            .limit(100)
        ).all()
        if len(pts) >= 2:
            shapes.append(
                {
                    "route_uid": rt.route_uid,
                    "route_short_name": rt.short_name,
                    "transport_mode": rt.transport_mode,
                    "color_hex": rt.color_hex,
                    "coordinates": [[p.latitude, p.longitude] for p in pts],
                }
            )

    reclaim_intel = get_reclaim_bus_intelligence(prefer_live=False)
    live_weather = get_chennai_live_weather(prefer_live=False)
    rel_map = reclaim_intel.get("route_reliability_map") or {}

    return {
        "horizon_minutes": horizon_minutes,
        "generated_at": now_ist.isoformat(),
        "source": "ChennaiGTFS + Reclaim MTC RT/Dwell/Bunching + Open-Meteo + LightGBM Quantiles",
        "freshness_status": "SIMULATED" if scenario != "normal" else "ESTIMATED",
        "data_type": "simulated" if scenario != "normal" else "predicted",
        "scenario": simulation_state.to_dict(),
        "stops": stop_points,
        "route_shapes": [
            {
                **sh,
                "bunching_pct": (rel_map.get(sh["route_short_name"]) or {}).get("bunching_pct"),
            }
            for sh in shapes
        ],
        "bunching_hotspots": reclaim_intel["bunching"]["hotspots"],
        "recent_bunched_pairs": reclaim_intel["bunching"]["recent_pairs"][:6],
        "active_incidents": reclaim_intel["incidents"],
        "dwell_summary": reclaim_intel["dwell_summary"],
        "live_weather": live_weather["current"],
    }


def build_forecast_grid(db: Session, route: Route, stop: Stop) -> dict:
    """Section 8 & 22: 5-minute step forecast grid from T+0 to T+120 with p10/p50/p90 & board_prob."""
    now_ist = datetime.now(IST)
    scenario = simulation_state.scenario
    points = []
    base_cp = estimate_crowd_pressure(db, route, stop, horizon_minutes=0, scenario=scenario)
    cap = max(1, base_cp["assumed_vehicle_capacity"])

    for step_m in range(0, cp_settings.HORIZON_MAX_MIN + 1, cp_settings.FORECAST_STEP_MIN):
        ts_step = now_ist + timedelta(minutes=step_m)
        cp = estimate_crowd_pressure(
            db, route, stop, horizon_minutes=step_m, scenario=scenario, target_hour_ist=ts_step.hour
        )
        phys = propagate_queue_and_occupancy(
            crowd_pressure_index=cp["crowd_pressure_index"],
            assumed_capacity=cap,
            capacity_basis=cp["capacity_basis"],
            headway_min=cp["estimated_headway_min"],
            horizon_minutes=step_m,
            rain_mm=cp["factors"]["rainfall_mm"],
        )
        lam = predict_lambda(
            stop_uid=stop.stop_uid,
            route_uid=route.route_uid,
            mode=route.transport_mode,
            ts=ts_step,
            rain_mm=cp["factors"]["rainfall_mm"],
            event_flag=1 if scenario == "chepauk_cricket" else 0,
            delay_min=max(0.0, cp["predicted_delay_seconds"] / 60.0),
            base_lam_hint=(cap * (cp["crowd_pressure_index"] / 100.0)) / max(5.0, cp["estimated_headway_min"]),
        )
        occ_p50 = round(phys.estimated_occupancy_pct / 100.0, 3)
        occ_p10 = round(max(0.05, occ_p50 * (lam["low"] / max(0.1, lam["median"]))), 3)
        occ_p90 = round(min(1.0, occ_p50 * (lam["high"] / max(0.1, lam["median"]))), 3)
        room = max(0.0, cap * (1.0 - occ_p50 * 0.85))
        b_prob = board_probability(lam["median"], cp["estimated_headway_min"], room, phys.waiting_passengers_p)

        points.append(
            {
                "horizon_minutes": step_m,
                "ts": ts_step.strftime("%H:%M"),
                "label": "Now" if step_m == 0 else f"+{step_m}m",
                "trip_id": route.short_name,
                "occ_p10": occ_p10,
                "occ_p50": occ_p50,
                "occ_p90": occ_p90,
                "level": _color_for_occ(occ_p50),
                "board_prob": b_prob,
                "confidence": "medium" if cp["confidence"] >= 0.6 else "low",
                "crowd_pressure_index": cp["crowd_pressure_index"],
                "estimated_occupancy_pct": phys.estimated_occupancy_pct,
                "waiting_passengers_p": phys.waiting_passengers_p,
                "crowd_level": cp["crowd_level"],
            }
        )

    return {
        "stop_id": stop.stop_uid,
        "stop_name": stop.name,
        "route_uid": route.route_uid,
        "route_short_name": route.short_name,
        "step_min": cp_settings.FORECAST_STEP_MIN,
        "source": "simulated" if scenario != "normal" else "predicted",
        "confidence": "medium",
        "last_updated": base_cp["last_updated"],
        "freshness_status": base_cp["freshness_status"],
        "points": points,
    }


def build_coach_xray_real(
    db: Session,
    vehicle_or_route_id: str,
    horizon_minutes: int = 15,
    origin_stop: str | None = None,
) -> dict | None:
    """
    Section 8 & 21 Coach X-Ray:
    Returns coach_estimates with crowd level & confidence badge ONLY (never exact headcount per coach).
    Resolves caller's origin_stop on this route when provided so crowd context matches the journey.
    """
    scenario = simulation_state.scenario
    veh = db.scalar(
        select(Vehicle).where(
            (Vehicle.vehicle_uid == vehicle_or_route_id) | (Vehicle.vehicle_uid == f"MTC:{vehicle_or_route_id}")
        )
    )
    route = None
    if veh and veh.route_uid:
        route = db.scalar(select(Route).where(Route.route_uid == veh.route_uid))
    if route is None:
        route = db.scalar(
            select(Route).where(
                (Route.route_uid == vehicle_or_route_id)
                | (Route.short_name == vehicle_or_route_id)
                | (Route.gtfs_route_id == vehicle_or_route_id)
            )
        )
    if route is None:
        return None

    stop = None
    if origin_stop:
        stop = db.scalar(
            select(Stop).where(
                Stop.transport_mode == route.transport_mode,
                (Stop.stop_uid == origin_stop) | (Stop.name.ilike(f"%{origin_stop.strip()}%")),
            ).limit(1)
        )
    if stop is None:
        tr = db.scalar(select(Trip).where(Trip.route_uid == route.route_uid).limit(1))
        if tr:
            st_row = db.scalar(select(StopTime).where(StopTime.trip_uid == tr.trip_uid).order_by(StopTime.stop_sequence).limit(1))
            if st_row:
                stop = db.scalar(select(Stop).where(Stop.stop_uid == st_row.stop_uid))
    if stop is None:
        stop = db.scalar(select(Stop).where(Stop.transport_mode == route.transport_mode).limit(1))
    if stop is None:
        return None

    cp = estimate_crowd_pressure(db, route, stop, horizon_minutes=horizon_minutes, scenario=scenario)
    phys = propagate_queue_and_occupancy(
        crowd_pressure_index=cp["crowd_pressure_index"],
        assumed_capacity=cp["assumed_vehicle_capacity"],
        capacity_basis=cp["capacity_basis"],
        headway_min=cp["estimated_headway_min"],
        horizon_minutes=horizon_minutes,
        rain_mm=cp["factors"]["rainfall_mm"],
    )

    if route.transport_mode == "bus":
        n_units = 3
        labels = ["Front Zone", "Middle Zone", "Rear Zone"]
        weights = np.array([1.22, 1.05, 0.73])
        zones = ["Front Door", "Center Aisle", "Rear Bench"]
        unit_types = ["Priority / Front", "Standing Zone", "Rear Seating"]
    elif route.transport_mode == "metro":
        n_units = 4
        labels = [f"Coach C{i}" for i in range(1, 5)]
        weights = np.array([0.82, 1.24, 1.18, 0.76])
        zones = ["Platform Zone A", "Platform Zone B", "Platform Zone C", "Platform Zone D"]
        unit_types = ["Unverified coach category"] * n_units
    else:
        n_units = cp_settings.SUBURBAN_COACHES
        labels = [f"Coach C{i}" for i in range(1, n_units + 1)]
        weights = np.interp(np.linspace(0, 7, n_units), range(8), [0.85, 1.10, 1.30, 1.25, 1.05, 0.90, 0.78, 0.77])
        zones = [f"Platform Zone {chr(65 + i)}" for i in range(n_units)]
        unit_types = ["Unverified coach category"] * n_units

    # Context-aware deterministic distribution: preserve model estimates while allowing
    # station, time and route context to change the relative coach profile.
    context_seed = sum(
        (idx + 1) * ord(char)
        for idx, char in enumerate(
            f"{route.short_name}|{stop.name}|{horizon_minutes}|{datetime.now().hour}|{datetime.now().weekday()}"
        )
    )
    weights = weights.astype(float).copy()
    for i in range(n_units):
        shift = 1.0 + (((context_seed + i * 23) % 21) - 10) * 0.012
        weights[i] *= shift
    rel_weights = weights / np.mean(weights)
    status_label = "SIMULATED" if scenario != "normal" else "ESTIMATED"
    conf_label = "medium" if cp["confidence"] >= 0.65 else "low"

    coaches = []
    for i in range(n_units):
        est_occ_pct = round(float(min(98.0, max(10.0, phys.estimated_occupancy_pct * rel_weights[i]))), 1)
        coaches.append(
            {
                "coach_id": f"{route.short_name}-C{i + 1}",
                "label": labels[i],
                "platform_zone": zones[i],
                "estimated_fill_band_pct": est_occ_pct,
                "crowd_level": classify_crowd_level(est_occ_pct),
                "confidence": conf_label,
                "coach_type": unit_types[i],
                "is_recommended": False,
                "measurement_status": status_label,
            }
        )

    best_idx = min(range(len(coaches)), key=lambda i: coaches[i]["estimated_fill_band_pct"])
    coaches[best_idx]["is_recommended"] = True

    return {
        "vehicle_id": veh.vehicle_uid if veh else route.route_uid,
        "vehicle_name": f"{route.short_name} · {route.long_name}",
        "route_uid": route.route_uid,
        "route_short_name": route.short_name,
        "transport_mode": route.transport_mode,
        "horizon_minutes": horizon_minutes,
        "overall_occupancy_pct": phys.estimated_occupancy_pct,
        "least_crowded_coach": coaches[best_idx]["label"],
        "recommended_platform_zone": coaches[best_idx]["platform_zone"],
        "recommendation_text": f"Estimate ({conf_label} confidence). Stand near {coaches[best_idx]['label']} ({coaches[best_idx]['platform_zone']}).",
        "measurement_status": status_label,
        "coach_sensor_available": False,
        "confidence": conf_label,
        "source": f"predicted ({cp['model_version']})" if scenario == "normal" else "simulated",
        "last_updated": cp["last_updated"],
        "disclaimer": (
            "Estimate only (no exact per-coach passenger counts): Neither MTC GTFS-RT, CMRL, nor Southern Railway "
            "exposes live coach headcounts. Coach X-Ray shows relative fill bands from platform-exit share profiles."
        ),
        "coach_estimates": coaches,
        "coaches": coaches,
    }
