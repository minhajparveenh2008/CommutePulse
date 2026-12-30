"""How full one specific service will be: this bus number (or train), at this time, for this ride.

Buses:  load = real MTC hourly crowding index x base load          (demand vs buses on the road)
               x position on the route                             (buses fill towards the middle of a trip)
               x gap since the previous service                    (queue build-up between vehicles)
               x weekend / holiday / rain / what-if factors
Trains: load = trained LightGBM crowd model for the stations on the ride x gap factor.
        Suburban stations outside the model: Tambaram's load x position on the route.

Always an estimate. No public passenger count exists for Chennai.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from math import hypot
import re

from sqlalchemy.orm import Session

from app.models.entities import Stop
from intelligence.config import settings as cfg
from intelligence.predict.crowd_load_adapter import predict_line_loads
from intelligence.predict.features import is_tn_holiday

# Model line -> (direction with rising station numbers, opposite direction)
METRO_LINES = {
    "L1_Blue": ("to Chennai Airport", "to Wimco Nagar Depot"),
    "L2_Green": ("to St Thomas Mount", "to Central"),
    "L4_Orange": ("to Vadapalani", "to Poonamallee Bypass"),
}
SUBURBAN_LINE = "South Line TBM-CGL"
OUTBOUND, INBOUND = "to Chengalpattu", "to Chennai Beach"
CITY_CENTRE = (13.0827, 80.2757)  # Chennai Central


@dataclass(frozen=True)
class Conditions:
    """Everything about the day that is the same for all services in one search."""

    day: datetime
    rain_mm: float = 0.0
    scenario: str = "normal"


def gap_factors(departures: list[int]) -> list[float]:
    """Riders keep arriving between services, so one after a long gap is fuller and one right behind another is emptier."""
    gaps = [b - a for a, b in zip(departures, departures[1:])]
    if not gaps or sum(gaps) == 0:
        return [1.0] * len(departures)
    mean = sum(gaps) / len(gaps)
    low, high = cfg.GAP_FACTOR_RANGE
    return [1.0] + [min(high, max(low, 1 - cfg.GAP_WEIGHT + cfg.GAP_WEIGHT * g / mean)) for g in gaps]


def position_factor(board: float, alight: float) -> float:
    """Average fullness over the ride. Even boarding and alighting gives 4x(1-x), highest mid-route."""
    points = [board + (alight - board) * i / 10 for i in range(11)]
    return max(cfg.POSITION_FACTOR_MIN, sum(4 * x * (1 - x) for x in points) / len(points))


def bus_hour_load(when: datetime, rain_mm: float = 0.0) -> float:
    """Load % at the busiest point of an average bus trip in this hour."""
    index = max(cfg.BUS_CROWD_INDEX_FLOOR, cfg.BUS_CROWD_INDEX_BY_HOUR[when.hour])
    day = cfg.HOLIDAY_FACTOR if is_tn_holiday(when) else cfg.WEEKEND_FACTOR.get(when.weekday(), 1.0)
    rain = cfg.RAIN_BUS_FACTOR if rain_mm > cfg.RAIN_TRIGGER_MM else 1.0
    return cfg.BUS_BASE_LOAD_PCT * index * day * rain


@lru_cache(maxsize=4096)
def _plain(name: str) -> str:
    return re.sub(r"[^a-z]", "", re.sub(r"\b(metro|station|jn|railway)\b", "", name.lower()))


def _find(loads: list[tuple[dict, float]], stop: Stop) -> int | None:
    """Model station number for a timetable stop, or None when the model does not cover it."""
    name = _plain(stop.name)
    for entry, _ in loads:
        known = _plain(entry["stop_name"])
        if known and (known in name or name in known):
            return entry["stop_seq"]
    return None


def _ride_average(loads: list[tuple[dict, float]], a: int, b: int) -> float:
    lo, hi = min(a, b), max(a, b)
    ride = [load for entry, load in loads if lo <= entry["stop_seq"] <= hi]
    return sum(ride) / len(ride)


def _metro_load(db: Session, board: Stop, alight: Stop, when: datetime, rain: float) -> float:
    whole_line: list[float] = []
    for line, (rising, falling) in METRO_LINES.items():
        loads = predict_line_loads(db, line, rising, when, rain)
        a, b = _find(loads, board), _find(loads, alight)
        if a is None or b is None or a == b:
            whole_line += [load for _, load in loads]
            continue
        return _ride_average(loads if b > a else predict_line_loads(db, line, falling, when, rain), a, b)
    return sum(whole_line) / max(1, len(whole_line))   # ride crosses two lines: use the network average


def _suburban_load(db: Session, board: Stop, alight: Stop, when: datetime, rain: float, place: float) -> float:
    def from_centre(stop: Stop) -> float:
        return hypot(stop.latitude - CITY_CENTRE[0], stop.longitude - CITY_CENTRE[1])

    direction = INBOUND if from_centre(alight) < from_centre(board) else OUTBOUND
    loads = predict_line_loads(db, SUBURBAN_LINE, direction, when, rain)
    a, b = _find(loads, board), _find(loads, alight)
    if a is not None and b is not None and a != b:
        return _ride_average(loads, a, b)
    # North of Tambaram is outside the model: take Tambaram, the nearest modelled station, as the busiest point of the
    # trip and let the train fill towards it and empty after it, the same rule as for buses.
    return place * next(load for entry, load in loads if entry["stop_seq"] == 1)


def service_load_pct(
    db: Session, mode: str, board: Stop, alight: Stop, minute: int, cond: Conditions,
    gap: float = 1.0, board_pos: float = 0.25, alight_pos: float = 0.75,
) -> float:
    when = cond.day.replace(hour=(minute // 60) % 24, minute=minute % 60)
    if mode == "bus":
        load = bus_hour_load(when, cond.rain_mm) * position_factor(board_pos, alight_pos)
    elif mode == "metro":
        load = _metro_load(db, board, alight, when, cond.rain_mm)
    else:
        load = _suburban_load(db, board, alight, when, cond.rain_mm, position_factor(board_pos, alight_pos))
    factor = cfg.WHAT_IF_LOAD_FACTOR.get(cond.scenario, 1.0)
    if cond.scenario == "chepauk_cricket" and any(s in board.name.lower() for s in cfg.EVENT_NEAR_STOPS):
        factor = cfg.EVENT_NEAR_FACTOR
    return round(min(cfg.MAX_LOAD_PCT, load * gap * factor), 1)


def typical_stop_load_pct(db: Session, mode: str, stop: Stop, when: datetime, rain_mm: float = 0.0) -> float:
    """Usual load at a stop in this hour, busiest direction. Used by the map, alerts and Coach X-Ray."""
    if mode == "bus":
        return bus_hour_load(when, rain_mm) * position_factor(0.25, 0.75)
    if mode == "metro":
        found: list[float] = []
        for line, directions in METRO_LINES.items():
            for direction in directions:
                loads = predict_line_loads(db, line, direction, when, rain_mm)
                seq = _find(loads, stop)
                found += [load for entry, load in loads if entry["stop_seq"] == seq]
        return max(found) if found else 30.0
    both = [predict_line_loads(db, SUBURBAN_LINE, d, when, rain_mm) for d in (INBOUND, OUTBOUND)]
    seq = _find(both[0], stop)
    busiest = max(load for loads in both for entry, load in loads if entry["stop_seq"] == (seq or 1))
    return busiest if seq else busiest * position_factor(0.25, 0.75)
