from __future__ import annotations
import math
from intelligence.config import settings


def max_walk_distance_m(time_left_min: float) -> float:
    usable_s = max(0.0, float(time_left_min) * 60.0 - float(settings.WALK_BUFFER_S))
    return min(float(settings.WALK_CAP_M), float(settings.WALK_SPEED_MS) * usable_s)


def reachable(distance_m: float, time_left_min: float) -> bool:
    return float(distance_m) <= max_walk_distance_m(time_left_min)


def distance_weight(room: float, distance_m: float) -> float:
    return round(max(0.0, float(room)) * math.exp(-max(0.0, float(distance_m)) / float(settings.DECAY_M)), 2)


def worth_the_walk(wait_saved_min: float, distance_m: float) -> bool:
    walk_time_min = (max(0.0, float(distance_m)) / max(0.1, float(settings.WALK_SPEED_MS))) / 60.0
    return float(wait_saved_min) > float(settings.WORTH_WALK_FACTOR) * walk_time_min


def filter_nearby_alternatives(options: list[dict], time_left_min: float = 6.0) -> list[dict]:
    """
    Section 8.3 & Acceptance Test #9:
    Excludes any alternative beyond max(WALK_CAP_M, WALK_SPEED_MS * (time_left - buffer)),
    weights reachable backups by room * exp(-distance / 300), and normalizes shares.
    """
    evaluated = []
    total_w = 0.0
    for opt in options:
        dist = float(opt.get("distance_m", 0.0))
        room = float(opt.get("room", 0.0))
        is_reach = reachable(dist, time_left_min)
        w = distance_weight(room, dist) if is_reach else 0.0
        total_w += w
        evaluated.append({**opt, "reachable": is_reach, "weight": w})

    for opt in evaluated:
        opt["nearby_share"] = round(opt["weight"] / total_w, 4) if (opt["reachable"] and total_w > 0) else 0.0
    return evaluated
