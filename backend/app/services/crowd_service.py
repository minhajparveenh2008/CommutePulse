from datetime import datetime, timedelta, timezone
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.data.adapters import TrafficAdapter, WeatherAdapter
from app.ml.physics import classify_crowd_level, propagate_physics_crowd
from app.ml.pipeline import ModelPredictor
from app.models.entities import HistoricalDemand, PassengerObservation, PredictionRecord, Route, Stop, Vehicle
from app.services.simulation_service import simulation_state


def _get_recent_counts(db: Session, route_id: int, stop_id: int, hour: int) -> list[float]:
    # Prefer recent verified real observations if present, else matching time-of-day synthetic history
    obs = db.scalars(
        select(PassengerObservation.observed_passengers)
        .where(
            PassengerObservation.route_id == route_id,
            PassengerObservation.stop_id == stop_id,
            PassengerObservation.verification_status == "verified",
        )
        .order_by(PassengerObservation.observation_timestamp.desc())
        .limit(4)
    ).all()
    if len(obs) >= 4:
        return list(reversed([float(x) for x in obs]))

    hist = db.scalars(
        select(HistoricalDemand.historical_passenger_count)
        .where(
            HistoricalDemand.route_id == route_id,
            HistoricalDemand.stop_id == stop_id,
            HistoricalDemand.hour == hour,
        )
        .order_by(HistoricalDemand.timestamp.desc())
        .limit(4)
    ).all()
    if hist:
        vals = list(reversed([float(x) for x in hist]))
        if obs:
            vals = (vals + [float(x) for x in obs])[-4:]
        return vals
    return []


def predict_stop_crowd(
    db: Session,
    route: Route,
    stop: Stop,
    horizon_minutes: int,
    target_hour: int | None = None,
    log_prediction: bool = False,
) -> dict:
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    hour = target_hour if target_hour is not None else now_ist.hour
    dow = now_ist.weekday()

    weather = WeatherAdapter.get_current_weather(rain_spike_sim=simulation_state.rain_spike)
    traffic = TrafficAdapter.get_traffic_level(
        hour=hour,
        rain_mm=weather["rainfall_mm"],
        chepauk_sim=simulation_state.chepauk_event_spike,
    )
    headway = route.typical_headway_min * (1.0 + 0.25 * traffic["traffic_level"])
    recent_counts = _get_recent_counts(db, route.id, stop.id, hour)

    ml_res = ModelPredictor.predict_stop_demand(
        db=db,
        route=route,
        stop_id=stop.id,
        horizon_minutes=horizon_minutes,
        hour=hour,
        day_of_week=dow,
        weather_condition=weather["condition"],
        rainfall_mm=weather["rainfall_mm"],
        temperature_c=weather["temperature_c"],
        traffic_level=traffic["traffic_level"],
        headway_min=headway,
        recent_counts=recent_counts,
        chepauk_event=simulation_state.chepauk_event_spike,
    )

    phys = propagate_physics_crowd(
        ml_predicted_demand=ml_res["predicted_demand"],
        vehicle_capacity=route.vehicle_capacity,
        headway_min=headway,
        typical_headway_min=route.typical_headway_min,
        transport_mode=route.transport_mode,
        horizon_minutes=horizon_minutes,
        rain_mm=weather["rainfall_mm"],
        chepauk_event=simulation_state.chepauk_event_spike,
        stop_name=stop.name,
    )

    if log_prediction:
        # Pair with latest synthetic/observed proxy only as demo baseline reference when available
        proxy_actual = recent_counts[-1] if recent_counts else None
        pred_rec = PredictionRecord(
            route_id=route.id,
            stop_id=stop.id,
            horizon_minutes=horizon_minutes,
            predicted_demand=ml_res["predicted_demand"],
            actual_demand=proxy_actual,
            abs_error=round(abs(ml_res["predicted_demand"] - proxy_actual), 2) if proxy_actual is not None else None,
            model_version=ml_res["model_version"],
            is_synthetic_context=True,
        )
        db.add(pred_rec)
        db.commit()

    return {
        "route_id": route.id,
        "route_code": route.code,
        "route_name": route.name,
        "stop_id": stop.id,
        "stop_name": stop.name,
        "transport_mode": route.transport_mode,
        "horizon_minutes": horizon_minutes,
        "predicted_demand": ml_res["predicted_demand"],
        "waiting_passengers_p": phys.waiting_passengers_p,
        "onboard_passengers_v": phys.onboard_passengers_v,
        "vehicle_capacity": phys.vehicle_capacity,
        "occupancy_pct": phys.occupancy_pct,
        "crowd_level": phys.crowd_level,
        "uncertainty_low": ml_res["uncertainty_low"],
        "uncertainty_high": ml_res["uncertainty_high"],
        "confidence_label": ml_res["confidence_label"],
        "confidence_note": ml_res["confidence_note"],
        "model_used": ml_res["model_used"],
        "model_version": ml_res["model_version"],
        "data_source": "ML + Physics Estimate (Synthetic Demo)",
        "physics_explanation": phys.explanation,
        "weather_context": {
            "condition": weather["condition"],
            "rainfall_mm": weather["rainfall_mm"],
            "temperature_c": weather["temperature_c"],
            "source": weather["source"],
        },
        "simulation_active": simulation_state.to_dict(),
    }


def build_heatmap(db: Session, horizon_minutes: int, mode: str | None = None) -> dict:
    settings = get_settings()
    routes_q = select(Route)
    if mode and mode != "all":
        routes_q = routes_q.where(Route.transport_mode == mode)
    routes = {r.id: r for r in db.scalars(routes_q).all()}

    stops = db.scalars(
        select(Stop).where(Stop.route_id.in_(list(routes.keys()))).order_by(Stop.route_id, Stop.sequence)
    ).all() if routes else []

    points = []
    for stop in stops:
        route = routes[stop.route_id]
        pred = predict_stop_crowd(db, route, stop, horizon_minutes=horizon_minutes, log_prediction=False)
        points.append(
            {
                "stop_id": stop.id,
                "stop_code": stop.code,
                "stop_name": stop.name,
                "route_id": route.id,
                "route_code": route.code,
                "route_name": route.name,
                "transport_mode": route.transport_mode,
                "latitude": stop.latitude,
                "longitude": stop.longitude,
                "predicted_demand": pred["predicted_demand"],
                "waiting_passengers_p": pred["waiting_passengers_p"],
                "occupancy_pct": pred["occupancy_pct"],
                "crowd_level": pred["crowd_level"],
                "uncertainty_range": [pred["uncertainty_low"], pred["uncertainty_high"]],
                "data_source": pred["data_source"],
            }
        )

    return {
        "horizon_minutes": horizon_minutes,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_source": "ML + Physics Estimate (Synthetic Chennai Demo)",
        "simulation_active": simulation_state.to_dict(),
        "thresholds": {
            "moderate": settings.crowd_threshold_moderate,
            "high": settings.crowd_threshold_high,
            "very_high": settings.crowd_threshold_very_high,
        },
        "stops": points,
    }


def build_timeline(db: Session, route: Route, stop: Stop) -> dict:
    points = []
    for h in (0, 15, 30, 60, 120):
        pred = predict_stop_crowd(db, route, stop, horizon_minutes=h, log_prediction=False)
        points.append(
            {
                "horizon_minutes": h,
                "label": "Now" if h == 0 else f"+{h}m",
                "predicted_demand": pred["predicted_demand"],
                "occupancy_pct": pred["occupancy_pct"],
                "crowd_level": pred["crowd_level"],
                "waiting_passengers_p": pred["waiting_passengers_p"],
                "onboard_passengers_v": pred["onboard_passengers_v"],
                "uncertainty_low": pred["uncertainty_low"],
                "uncertainty_high": pred["uncertainty_high"],
            }
        )
    return {
        "route_id": route.id,
        "route_code": route.code,
        "stop_id": stop.id,
        "stop_name": stop.name,
        "data_source": "ML + Physics Trajectory (Synthetic Demo)",
        "points": points,
    }


def build_coach_xray(db: Session, vehicle_id: str, horizon_minutes: int = 15) -> dict | None:
    route = db.scalar(select(Route).where(Route.code == vehicle_id))
    if route is None and vehicle_id.isdigit():
        route = db.get(Route, int(vehicle_id))
    if route is None:
        return None

    vehicle = db.scalar(select(Vehicle).where(Vehicle.route_id == route.id))
    # Use busiest mid-corridor interchange stop for vehicle occupancy estimation
    stops = db.scalars(select(Stop).where(Stop.route_id == route.id).order_by(Stop.sequence)).all()
    anchor_stop = next((s for s in stops if s.is_interchange and s.sequence > 1), stops[0])
    pred = predict_stop_crowd(db, route, anchor_stop, horizon_minutes=horizon_minutes, log_prediction=False)

    total_est = int(round(pred["onboard_passengers_v"]))
    total_cap = route.vehicle_capacity
    n_units = route.coach_count

    # Deterministic coach-level boarding skew profile (stairs/footbridge near front/center coaches)
    if route.transport_mode == "bus":
        labels = ["Front Zone", "Middle Zone", "Rear Zone"]
        weights = np.array([1.22, 1.05, 0.73])
        zone_names = ["Front Door", "Center Aisle", "Rear Bench"]
        coach_types = ["Priority / Front", "Standing Zone", "Rear Seating"]
    elif n_units == 4:
        labels = [f"Coach C{i}" for i in range(1, 5)]
        weights = np.array([0.82, 1.24, 1.18, 0.76])
        zone_names = ["Zone A", "Zone B", "Zone C", "Zone D"]
        coach_types = ["General", "Central Staircase", "Central Staircase", "General / Quieter"]
    else:
        labels = [f"Coach C{i}" for i in range(1, n_units + 1)]
        raw_w = [0.85, 1.10, 1.30, 1.25, 1.05, 0.90, 0.78, 0.77][:n_units]
        weights = np.array(raw_w)
        zone_names = [f"Zone {chr(65 + i)}" for i in range(n_units)]
        coach_types = ["Unverified - classification unavailable"] * n_units

    # Deterministic service-and-context distribution. It uses the route, anchor stop,
    # target hour and day type to vary existing platform-skew estimates; no random values.
    now_context = datetime.now(timezone.utc)
    context_seed = sum(
        (idx + 1) * ord(char)
        for idx, char in enumerate(
            f"{route.code}|{anchor_stop.name}|{horizon_minutes}|{now_context.hour}|{now_context.weekday()}"
        )
    )
    for idx in range(len(weights)):
        skew = 1.0 + (((context_seed + idx * 17) % 19) - 9) * 0.012
        weights[idx] = weights[idx] * skew
    weights = weights / weights.sum()
    unit_cap = max(1, total_cap // n_units)
    raw_counts = total_est * weights
    coaches = []
    for idx in range(n_units):
        est_pax = int(min(unit_cap * 1.15, max(0, round(raw_counts[idx]))))
        occ_pct = round((est_pax / unit_cap) * 100.0, 1)
        coaches.append(
            {
                "coach_id": f"{route.code}-C{idx + 1}",
                "label": labels[idx],
                "platform_zone": zone_names[idx],
                "estimated_passengers": est_pax,
                "capacity": unit_cap,
                "occupancy_pct": occ_pct,
                "crowd_level": classify_crowd_level(occ_pct),
                "coach_type": coach_types[idx],
                "is_recommended": False,
                "data_label": "Simulated Coach Distribution (Model Estimate)",
            }
        )

    best_idx = min(range(len(coaches)), key=lambda i: coaches[i]["occupancy_pct"])
    coaches[best_idx]["is_recommended"] = True

    overall_pct = round((sum(c["estimated_passengers"] for c in coaches) / max(1, total_cap)) * 100.0, 1)

    return {
        "vehicle_id": route.code,
        "vehicle_name": f"{route.code} · {route.name}",
        "route_id": route.id,
        "route_code": route.code,
        "route_name": route.name,
        "transport_mode": route.transport_mode,
        "direction_label": vehicle.direction_label if vehicle else f"Towards {route.destination_name}",
        "horizon_minutes": horizon_minutes,
        "total_estimated_passengers": sum(c["estimated_passengers"] for c in coaches),
        "total_capacity": total_cap,
        "overall_occupancy_pct": overall_pct,
        "least_crowded_coach": coaches[best_idx]["label"],
        "recommended_platform_zone": coaches[best_idx]["platform_zone"],
        "data_status_badge": "Simulated + Model Estimate",
        "disclaimer": (
            "IMPORTANT DATA LIMITATION: Standard GTFS feeds do not provide actual coach-level passenger counts "
            "and CommutePulse uses zero onboard hardware sensors. Per-coach distributions shown here are simulated "
            "platform-skew estimates derived from our ML + physics corridor forecast, not verified onboard occupancy."
        ),
        "coaches": coaches,
    }
