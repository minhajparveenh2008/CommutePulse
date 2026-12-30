from datetime import datetime, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.entities import Route, Stop
from app.schemas.api_schemas import RecommendationRequest
from app.services.crowd_service import build_coach_xray, predict_stop_crowd
from app.services.simulation_service import simulation_state

# In-memory stability cache to prevent recommendation flip-flops on minor noise
_STABILITY_CACHE: dict[tuple[str, str, str], tuple[int, float]] = {}
STABILITY_HYSTERESIS_DELTA = 0.03


def _add_minutes_str(hhmm: str, add_min: int) -> str:
    base = datetime.strptime(hhmm, "%H:%M")
    nxt = base + timedelta(minutes=add_min)
    return nxt.strftime("%H:%M")


def _preference_weights(req: RecommendationRequest) -> tuple[float, float, float, float]:
    if req.weights is not None:
        total = req.weights.w1_time + req.weights.w2_crowd + req.weights.w3_reliability + req.weights.w4_transfer
        if total > 0:
            return (
                req.weights.w1_time / total,
                req.weights.w2_crowd / total,
                req.weights.w3_reliability / total,
                req.weights.w4_transfer / total,
            )
    if req.preference == "fastest":
        return (0.55, 0.20, 0.15, 0.10)
    if req.preference == "balanced":
        return (0.40, 0.35, 0.15, 0.10)
    return (0.25, 0.50, 0.15, 0.10)  # least_crowded


def generate_recommendations(db: Session, req: RecommendationRequest) -> dict:
    w1, w2, w3, w4 = _preference_weights(req)
    load_guard_cap = req.load_guard_threshold_pct or simulation_state.load_guard_max_occupancy_pct
    dep_hour = int(req.departure_time.split(":")[0])

    routes = db.scalars(select(Route)).all()
    all_stops = db.scalars(select(Stop).order_by(Stop.route_id, Stop.sequence)).all()
    stops_by_route: dict[int, list[Stop]] = {}
    for s in all_stops:
        stops_by_route.setdefault(s.route_id, []).append(s)

    candidates: list[dict] = []

    for route in routes:
        if req.transport_mode != "all" and route.transport_mode != req.transport_mode:
            continue
        r_stops = stops_by_route.get(route.id, [])
        origin_stop = next((s for s in r_stops if s.name.lower() == req.origin.lower()), None)
        dest_stop = next((s for s in r_stops if s.name.lower() == req.destination.lower()), None)

        # Direct route match or corridor overlap (1 transfer if only origin or destination matches)
        if origin_stop and dest_stop:
            transfer_count = 0
            span_ratio = max(0.35, abs(dest_stop.sequence - origin_stop.sequence) / max(1, len(r_stops) - 1))
            est_travel = round(route.base_travel_min * span_ratio, 1)
            target_stop = origin_stop
        elif origin_stop or dest_stop:
            transfer_count = 1
            est_travel = round(route.base_travel_min * 0.78 + 8.0, 1)
            target_stop = origin_stop or dest_stop
        else:
            continue

        # Evaluate nominal departure (+0m) and shifted calm departure (+15m)
        for offset_min in (0, 15):
            eval_horizon = min(120, req.horizon_minutes + offset_min)
            if eval_horizon not in (0, 15, 30, 60, 120):
                eval_horizon = 30 if eval_horizon <= 45 else 60
            pred = predict_stop_crowd(
                db,
                route,
                target_stop,
                horizon_minutes=eval_horizon,
                target_hour=(dep_hour + (offset_min // 60)) % 24,
                log_prediction=False,
            )
            occ = pred["occupancy_pct"]
            expected_wait = round(route.typical_headway_min * 0.5 + offset_min * 0.25, 1)

            # Normalized objective components in [0, 1+]
            norm_time = (est_travel + expected_wait) / 70.0
            norm_crowd = occ / 100.0
            norm_reliability_penalty = 1.0 - route.reliability_score
            norm_transfer = transfer_count * 0.5

            j_score = round(
                w1 * norm_time + w2 * norm_crowd + w3 * norm_reliability_penalty + w4 * norm_transfer,
                4,
            )
            passed_guard = occ <= load_guard_cap
            xray = build_coach_xray(db, route.code, horizon_minutes=eval_horizon)
            coach_hint = (
                f"Board {xray['least_crowded_coach']} ({xray['recommended_platform_zone']})"
                if xray
                else "Check Coach X-Ray before boarding"
            )

            candidates.append(
                {
                    "route_id": route.id,
                    "route_code": route.code,
                    "route_name": route.name,
                    "transport_mode": route.transport_mode,
                    "suggested_departure": _add_minutes_str(req.departure_time, max(3, int(round(expected_wait)) + offset_min)),
                    "estimated_travel_min": round(est_travel),
                    "expected_wait_min": round(expected_wait),
                    "transfer_count": transfer_count,
                    "predicted_demand": pred["predicted_demand"],
                    "occupancy_pct": occ,
                    "crowd_level": pred["crowd_level"],
                    "objective_score_j": j_score,
                    "load_guard_passed": passed_guard,
                    "load_guard_note": (
                        f"Load Guard approved: {occ:.1f}% ≤ {load_guard_cap:.0f}% cap (prevents herd overcrowding)."
                        if passed_guard
                        else f"Excluded by Load Guard: {occ:.1f}% exceeds {load_guard_cap:.0f}% cap."
                    ),
                    "confidence_label": pred["confidence_label"],
                    "uncertainty_interval": [pred["uncertainty_low"], pred["uncertainty_high"]],
                    "explanation": (
                        f"Selected via J = {w1:.2f}T + {w2:.2f}C + {w3:.2f}R + {w4:.2f}N = {j_score:.3f}. "
                        + pred["physics_explanation"]
                    ),
                    "coach_hint": coach_hint,
                }
            )

    if not candidates:
        return {
            "origin": req.origin,
            "destination": req.destination,
            "departure_time": req.departure_time,
            "route_available": False,
            "has_viable_alternative": False,
            "honest_status_message": "No valid direct or corridor-matched route exists for this origin and destination.",
            "primary_decision": None,
            "alternatives": [],
        }

    # Sort best objective first (preferring Load Guard compliant options)
    candidates.sort(key=lambda c: (not c["load_guard_passed"], c["objective_score_j"]))
    primary = {**candidates[0], "option_type": "primary"}

    # Hysteresis stability guard
    cache_key = (req.origin.lower(), req.destination.lower(), req.preference)
    stability_applied = False
    stability_note = (
        f"Stability guard active (ΔJ hysteresis = {STABILITY_HYSTERESIS_DELTA:.2f}): "
        "prevents minor prediction fluctuations from flipping recommendations."
    )
    if cache_key in _STABILITY_CACHE:
        prev_route_id, prev_j = _STABILITY_CACHE[cache_key]
        prev_match = next((c for c in candidates if c["route_id"] == prev_route_id), None)
        if prev_match and prev_match["route_id"] != primary["route_id"]:
            if abs(prev_match["objective_score_j"] - primary["objective_score_j"]) < STABILITY_HYSTERESIS_DELTA:
                primary = {**prev_match, "option_type": "primary"}
                stability_applied = True
                stability_note = (
                    f"Stability guard preserved {primary['route_code']} because alternative ΔJ < {STABILITY_HYSTERESIS_DELTA:.2f}."
                )
    _STABILITY_CACHE[cache_key] = (primary["route_id"], primary["objective_score_j"])

    # Pick viable alternatives strictly passing Load Guard and different from primary route/time
    viable_alts = [
        {**c, "option_type": "alternative"}
        for c in candidates
        if c["load_guard_passed"]
        and (c["route_id"] != primary["route_id"] or c["suggested_departure"] != primary["suggested_departure"])
    ]
    # Deduplicate by route_code
    seen_codes = set()
    dedup_alts = []
    for a in viable_alts:
        if a["route_code"] not in seen_codes:
            seen_codes.add(a["route_code"])
            dedup_alts.append(a)

    has_viable_alt = len(dedup_alts) > 0
    honest_msg = (
        f"Found {len(dedup_alts)} Load Guard-approved alternative(s) under {load_guard_cap:.0f}% occupancy."
        if has_viable_alt
        else (
            f"No calmer alternative currently meets the {load_guard_cap:.0f}% Load Guard occupancy cap "
            "(all alternate corridors are also heavily loaded). Consider delaying departure by 20–30 minutes."
        )
    )

    return {
        "origin": req.origin,
        "destination": req.destination,
        "departure_time": req.departure_time,
        "preference": req.preference,
        "weights_used": {
            "w1_time": round(w1, 3),
            "w2_crowd": round(w2, 3),
            "w3_reliability": round(w3, 3),
            "w4_transfer": round(w4, 3),
        },
        "load_guard_threshold_pct": load_guard_cap,
        "stability_applied": stability_applied,
        "stability_note": stability_note,
        "has_viable_alternative": has_viable_alt,
        "honest_status_message": honest_msg,
        "primary_decision": primary,
        "alternatives": dedup_alts[:2],
        "simulation_active": simulation_state.to_dict(),
        "data_source": "ML + Physics + Load Guard (Synthetic Demo)",
    }
