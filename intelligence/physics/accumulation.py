from dataclasses import dataclass
from intelligence.predictions.crowd_pressure import classify_crowd_level


@dataclass
class PhysicsAccumulationState:
    waiting_passengers_p: float
    onboard_passengers_v: float
    vehicle_capacity: int
    capacity_basis: str
    estimated_occupancy_pct: float
    crowd_level: str
    explanation: str


def propagate_queue_and_occupancy(
    crowd_pressure_index: float,
    assumed_capacity: int,
    capacity_basis: str,
    headway_min: float,
    horizon_minutes: int,
    rain_mm: float = 0.0,
    verified_onboard: int | None = None,
    verified_waiting: int | None = None,
    verified_left_behind: int | None = None,
) -> PhysicsAccumulationState:
    """
    Implements strict separation of stop waiting queue P(t) and onboard passengers V(t):
      P(t+1) = max(0, P(t) + Arrivals(t) - Boardings(t) - LeavingQueue(t))
      V(t+1) = clip(V(t) + Boardings(t) - Alightings(t), 0, VehicleCapacity)
      Occupancy = EstimatedPassengers / VehicleCapacity * 100
    """
    cap = max(1, int(assumed_capacity))
    steps = max(1, (horizon_minutes // 15) + 1)

    # Seed initial state proportionally to estimated crowd pressure (never claimed as live headcount)
    v_onboard = (
        float(min(cap, max(0, int(verified_onboard))))
        if verified_onboard is not None
        else cap * min(0.88, max(0.12, (crowd_pressure_index / 100.0) * 0.85))
    )
    p_wait = (
        float(max(0, int(verified_waiting)))
        if verified_waiting is not None
        else max(1.0, cap * 0.08 * (crowd_pressure_index / 60.0))
    )
    arrivals_per_step = max(
        1.0,
        cap * 0.09 * (crowd_pressure_index / 65.0) * (1.15 if rain_mm > 2.0 else 1.0) * min(1.5, max(0.7, headway_min / 10.0)),
    )

    if verified_onboard is not None:
        left_behind = float(max(0, int(verified_left_behind or 0)))
        occ_pct = round((v_onboard / cap) * 100.0, 1)
        level = classify_crowd_level(occ_pct)
        explanation = (
            f"Conductor-recorded ETM occupancy: V(t)={v_onboard:.0f}/{cap} "
            f"({occ_pct:.1f}% occupancy, P={p_wait:.0f} waiting, "
            f"{left_behind:.0f} left behind). No duplicate ticket events are included."
        )
        return PhysicsAccumulationState(
            waiting_passengers_p=p_wait,
            onboard_passengers_v=v_onboard,
            vehicle_capacity=cap,
            capacity_basis=capacity_basis,
            estimated_occupancy_pct=occ_pct,
            crowd_level=level,
            explanation=explanation,
        )

    balked_total = 0.0
    for _ in range(steps):
        alightings = v_onboard * 0.25
        free_space = max(0.0, cap - (v_onboard - alightings))
        boardings = min(p_wait + arrivals_per_step * 0.70, free_space)
        unboarded = max(0.0, p_wait + arrivals_per_step - boardings)
        leaving = unboarded * 0.08
        balked_total += leaving

        p_wait = max(0.0, p_wait + arrivals_per_step - boardings - leaving)
        v_onboard = max(0.0, min(float(cap), v_onboard - alightings + boardings))

    occ_pct = round((v_onboard / cap) * 100.0, 1)
    level = classify_crowd_level(occ_pct)

    explanation = (
        f"Physics propagation ({steps} step(s)): P(t)={p_wait:.0f} waiting pax kept separate from "
        f"V(t)={v_onboard:.0f}/{cap} onboard pax ({capacity_basis}). "
        f"Estimated Occupancy = ({v_onboard:.0f} / {cap}) * 100 = {occ_pct:.1f}% (~{balked_total:.0f} queue balked)."
    )

    return PhysicsAccumulationState(
        waiting_passengers_p=round(p_wait, 1),
        onboard_passengers_v=round(v_onboard, 1),
        vehicle_capacity=cap,
        capacity_basis=capacity_basis,
        estimated_occupancy_pct=occ_pct,
        crowd_level=level,
        explanation=explanation,
    )
