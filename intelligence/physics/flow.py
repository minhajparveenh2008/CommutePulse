from dataclasses import dataclass


@dataclass
class BoardStepResult:
    room: int
    boarding: int
    new_occupancy: int
    left_behind: int


def board_step(capacity: int, occupancy: int, alighting: int, waiting: int) -> BoardStepResult:
    """Conservation-preserving boarding step at a single stop."""
    cap = max(1, int(capacity))
    occ = max(0, min(cap, int(occupancy)))
    alight = max(0, min(occ, int(alighting)))
    wait = max(0, int(waiting))

    room = cap - (occ - alight)
    boarding = min(wait, room)
    new_occupancy = occ - alight + boarding
    left_behind = wait - boarding

    return BoardStepResult(
        room=room,
        boarding=boarding,
        new_occupancy=new_occupancy,
        left_behind=left_behind,
    )


def run_route(
    capacity: int,
    stops: list[str],
    demand_by_stop: list[tuple[int, int]],
    initial_occupancy: int = 0,
    initial_carried_wait: int = 0,
) -> dict:
    """
    Walks a vehicle stop-by-stop along a route, conserving passengers and
    carrying left-behind riders into the queue for the next vehicle.
    demand_by_stop: list of (arrivals_waiting_at_stop, alighting_count) per stop.
    """
    occ = max(0, min(capacity, int(initial_occupancy)))
    total_alighted = 0
    total_boarded = 0
    total_waiting_input = initial_carried_wait
    carried_wait = initial_carried_wait
    stop_states = []

    for idx, stop_id in enumerate(stops):
        new_arrivals, alight = demand_by_stop[idx] if idx < len(demand_by_stop) else (0, 0)
        alight = min(occ, max(0, int(alight)))
        total_waiting_input += max(0, int(new_arrivals))
        waiting = carried_wait + max(0, int(new_arrivals))

        step = board_step(capacity=capacity, occupancy=occ, alighting=alight, waiting=waiting)
        occ = step.new_occupancy
        carried_wait = step.left_behind
        total_alighted += alight
        total_boarded += step.boarding

        stop_states.append(
            {
                "stop_id": stop_id,
                "occupancy": occ,
                "boarding": step.boarding,
                "alighting": alight,
                "left_behind": step.left_behind,
                "occupancy_pct": round((occ / capacity) * 100.0, 1),
            }
        )

    return {
        "final_occupancy": occ,
        "final_left_behind": carried_wait,
        "total_in": initial_occupancy + total_waiting_input,
        "total_out_plus_onboard_plus_waiting": total_alighted + occ + carried_wait,
        "stops": stop_states,
    }
