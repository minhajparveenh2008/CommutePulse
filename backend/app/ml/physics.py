from dataclasses import dataclass
from app.core.config import get_settings


@dataclass
class PhysicsPropagationResult:
    waiting_passengers_p: float
    onboard_passengers_v: float
    vehicle_capacity: int
    occupancy_pct: float
    crowd_level: str
    explanation: str


def classify_crowd_level(occupancy_pct: float) -> str:
    settings = get_settings()
    if occupancy_pct >= settings.crowd_threshold_very_high:
        return "very_high"
    if occupancy_pct >= settings.crowd_threshold_high:
        return "high"
    if occupancy_pct >= settings.crowd_threshold_moderate:
        return "moderate"
    return "low"


def propagate_physics_crowd(
    ml_predicted_demand: float,
    vehicle_capacity: int,
    headway_min: float,
    typical_headway_min: float,
    transport_mode: str,
    horizon_minutes: int,
    rain_mm: float = 0.0,
    chepauk_event: bool = False,
    stop_name: str = "",
) -> PhysicsPropagationResult:
    """
    Combines ML demand estimate with discrete-time passenger queue accumulation
    and onboard vehicle occupancy propagation without double-counting:

      P(t+1) = max(0, P(t) + A(t) - B(t) - L(t))
      V(t+1) = clip(V(t) + Boarding(t) - Alighting(t), 0, Capacity)
      Occupancy % = (V(t) / Capacity) * 100
    """
    cap = max(1, int(vehicle_capacity))
    steps = max(1, (horizon_minutes // 15) + 1)

    # Initial state separated cleanly into waiting queue P(0) and onboard V(0)
    p_wait = max(1.0, ml_predicted_demand * 0.22)
    v_onboard = min(float(cap), max(2.0, ml_predicted_demand * 0.72))

    # Contextual arrival/headway multipliers
    headway_ratio = max(0.7, min(2.2, headway_min / max(1.0, typical_headway_min)))
    weather_arrival_boost = 1.12 if (rain_mm > 2.0 and transport_mode in ("metro", "suburban_train")) else 1.08 if rain_mm > 2.0 else 1.0
    event_boost = 1.38 if (chepauk_event and any(k in stop_name for k in ("Chepauk", "Beach", "Guindy", "Central"))) else (1.10 if chepauk_event else 1.0)

    arrival_rate_per_step = max(1.0, (ml_predicted_demand * 0.26) * headway_ratio * weather_arrival_boost * event_boost)

    total_left_queue = 0.0
    for _ in range(steps):
        alighting = min(v_onboard, v_onboard * 0.24)
        available_space = max(0.0, cap - (v_onboard - alighting))
        # People waiting who can board this vehicle wave
        boarding = min(p_wait + arrival_rate_per_step * 0.7, available_space)
        # Queue balking / leaving without boarding if wait grows excessive
        unboarded = max(0.0, p_wait + arrival_rate_per_step - boarding)
        balking_l = unboarded * (0.14 if headway_ratio > 1.25 else 0.06)
        total_left_queue += balking_l

        p_wait = max(0.0, p_wait + arrival_rate_per_step - boarding - balking_l)
        v_onboard = max(0.0, min(float(cap), v_onboard - alighting + boarding))

    occ_pct = round((v_onboard / cap) * 100.0, 1)
    level = classify_crowd_level(occ_pct)

    factors = []
    if rain_mm > 2.0:
        factors.append(f"rain={rain_mm:.1f}mm (+arrival/headway load)")
    if chepauk_event:
        factors.append("Chepauk stadium spillover active")
    if headway_ratio > 1.15:
        factors.append(f"elevated headway {headway_min:.0f}m vs {typical_headway_min:.0f}m baseline")
    factor_str = "; ".join(factors) if factors else "normal schedule & weather conditions"

    explanation = (
        f"ML demand forecast {ml_predicted_demand:.0f} pax propagated via P(t+1)=P+A-B-L & "
        f"V(t+1)=V+B-Alight ({factor_str}). Est. waiting P={p_wait:.0f} pax, "
        f"est. onboard V={v_onboard:.0f}/{cap} ({occ_pct:.1f}% occupancy, ~{total_left_queue:.0f} queue balked)."
    )

    return PhysicsPropagationResult(
        waiting_passengers_p=round(p_wait, 1),
        onboard_passengers_v=round(v_onboard, 1),
        vehicle_capacity=cap,
        occupancy_pct=occ_pct,
        crowd_level=level,
        explanation=explanation,
    )
