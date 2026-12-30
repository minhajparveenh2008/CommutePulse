"""Coach X-Ray: choose one bus or train and see which part of it has space.

No bus or train in Chennai reports how full each coach is, so every number here is an estimate in two steps:
1. How full the whole vehicle is: the same forecast the Crowd Map shows for it.
2. How that crowd is spread inside. Trains: riders fill the coaches that stop near the station entrances, whose real
   positions are in the station data. Buses: riders gather at the two doors, then move inside along the route.
The parts always average out to the vehicle's own forecast.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import re

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Stop
from app.services.map_geometry import LonLat, Track, to_xy
from app.services.map_service import (
    RailTrip, cached, crowd_value, leg_loads, nice_name, rail_path, recent_buses, shown_moment, stop_point, trips_running,
)
from intelligence.config import settings as cfg
from intelligence.predictions.service_load import Conditions

COACHES = {"metro": (cfg.METRO_COACHES, cfg.METRO_COACH_M), "suburban_train": (cfg.SUBURBAN_COACHES, cfg.SUBURBAN_COACH_M)}
BUS_ADVICE = {
    ("Front", "left"): "Get in at the front door and stay near it.",
    ("Front", "right"): "Get in at the front door and cross to the driver's side.",
    ("Middle", "left"): "Get in at either door and move to the middle.",
    ("Middle", "right"): "Get in at either door, move to the middle and cross to the driver's side.",
    ("Rear", "left"): "Get in at the rear door and stay near it.",
    ("Rear", "right"): "Get in at the rear door and cross to the driver's side.",
}


@dataclass(frozen=True)
class Entrance:
    name: str | None   # "Entrance A1", or None when the station data gives it no number
    point: LonLat


@dataclass(frozen=True)
class RunningTrain:
    id: str
    trip: RailTrip
    day: datetime
    leg: int        # between calls[leg] and calls[leg + 1]
    boards_at: int  # the next station where riders can get on


# ---------------------------------------------------------------- spreading the crowd

def spread(load_pct: float, weights: np.ndarray) -> list[float]:
    """Splits a vehicle's load over its parts. The parts average the load; a fuller vehicle is filled more evenly."""
    full = min(1.0, load_pct / 100)
    uneven = cfg.XRAY_UNEVEN + (cfg.XRAY_UNEVEN_WHEN_FULL - cfg.XRAY_UNEVEN) * full
    return [float(p) for p in load_pct * (1 + uneven * (weights / weights.mean() - 1))]


def coach_centres(mode: str) -> np.ndarray:
    """Metres from the middle of the train to the middle of each coach, front coach first."""
    count, length = COACHES[mode]
    return ((count - 1) / 2 - np.arange(count)) * length


def boarding_share(centres: np.ndarray, entrances_m: list[float]) -> np.ndarray:
    """How many of a station's riders pick each coach (1.0 = average), from how far along the platform they arrive."""
    if not entrances_m:
        return np.ones(len(centres))
    ends = np.clip(entrances_m, centres[-1], centres[0])   # an entrance beyond the platform leads to its end
    share = np.exp(-np.abs(centres[:, None] - ends[None, :]) / cfg.XRAY_WALK_M).sum(axis=1)
    return share / share.mean()


# ---------------------------------------------------------------- station entrances

def _entrances(db: Session, mode: str) -> tuple[dict[str, LonLat], dict[str, list[Entrance]]]:
    """(middle of each station, entrances of each station), by station name in capitals."""
    def build():
        middles, doors = {}, defaultdict(list)
        for stop in db.scalars(select(Stop).where(Stop.transport_mode == mode).order_by(Stop.stop_uid)):
            station, is_entrance, code = re.fullmatch(r"(.*?)(?: (ENTRANCE) ?(.*))?", stop.name.strip().upper()).groups()
            if is_entrance:
                doors[station].append(Entrance(f"Entrance {code}" if code else None, stop_point(stop)))
            elif station not in middles or ":STN_" in stop.stop_uid:   # the station itself, not one of its platforms
                middles[station] = stop_point(stop)
        return middles, dict(doors)
    return cached(("entrances", mode), build)


def _entrance_offsets(db: Session, mode: str, trip: RailTrip, i: int) -> list[tuple[float, Entrance]]:
    """Entrances of the trip's station i, as metres ahead of (+) or behind (-) the middle of the stopped train."""
    middles, doors = _entrances(db, mode)
    station = trip.calls[i].stop.name.strip().upper()
    found = doors.get(station, [])
    if not found:
        return []
    middle = middles.get(station, stop_point(trip.calls[i].stop))
    leaving = i < len(trip.calls) - 1
    a, b = (trip.calls[i].stop, trip.calls[i + 1].stop) if leaving else (trip.calls[i - 1].stop, trip.calls[i].stop)
    track = Track(np.array(rail_path(db, mode, a, b)))
    here, there = (0.0, 200.0) if leaving else (max(0.0, track.length - 200), track.length)
    start, end = to_xy(np.array([track.at(here), track.at(min(there, track.length))]))
    heading = (end - start) / max(1.0, float(np.hypot(*(end - start))))
    return [(float((to_xy(np.array([e.point]))[0] - to_xy(np.array([middle]))[0]) @ heading), e) for e in found]


def train_weights(db: Session, mode: str, trip: RailTrip, leg: int) -> np.ndarray:
    """Relative crowd per coach on one leg: riders who got on at each station so far, fewer of them the longer ago."""
    centres = coach_centres(mode)
    aboard = np.zeros(len(centres))
    for i in range(leg + 1):
        aboard = aboard * cfg.XRAY_ABOARD_KEEP + boarding_share(centres, [m for m, _ in _entrance_offsets(db, mode, trip, i)])
    return aboard


# ---------------------------------------------------------------- the vehicles to choose from

def _train_now(uid: str, trip: RailTrip, day: datetime, when: datetime) -> RunningTrain:
    minute = (when - day).total_seconds() / 60
    last = len(trip.calls) - 2
    leg = next((i for i in range(last + 1) if trip.calls[i + 1].arrive > minute), last)
    waiting = minute < trip.calls[0].depart
    return RunningTrain(uid, trip, day, leg, 0 if waiting else leg + 1)


def _list_trains(db: Session, mode: str, when: datetime, cond: Conditions) -> tuple[list[dict], dict[str, RunningTrain]]:
    rows, trains = [], {}
    for uid, trip, day in trips_running(db, mode, when):
        train = _train_now(uid, trip, day, when)
        trains[uid] = train
        station = nice_name(trip.calls[train.boards_at].stop.name)
        ending = train.boards_at == len(trip.calls) - 1
        starts = day + timedelta(minutes=trip.calls[0].depart)
        rows.append({
            "id": uid, "route_uid": trip.route_uid,
            "code": trip.line if mode == "metro" else trip.code,
            "title": f"To {trip.towards}",
            "detail": f"{starts:%H:%M} from {nice_name(trip.calls[0].stop.name)}",
            "place": f"{'Ends at' if ending else 'Starts at' if train.boards_at == 0 else 'Next:'} {station}",
            **crowd_value(leg_loads(db, mode, trip, day, cond)[train.leg]),
        })
    return rows, trains


def _list_buses(buses: list[dict]) -> list[dict]:
    return [{
        "id": bus["id"], "route_uid": bus["route_uid"], "code": bus["code"] or "Bus",
        "title": " to ".join(part.strip().title() for part in re.split(r" to ", bus["name"] or "Route not known", flags=re.I)),
        "detail": f"Bus {bus['id'].split(':')[-1]}", "place": "Waiting at the terminus" if bus["parked"] else None,
        "pct": bus["pct"], "level": bus["level"],
    } for bus in buses]


def _natural(text: str) -> list:
    """Sorts 5A before 21G before 102."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", text.upper())]


def _matching(rows: list[dict], q: str, route: str | None) -> list[dict]:
    """Vehicles that fit the search. The exact route comes first; waiting buses and ending trains last."""
    wanted = " ".join(q.lower().split())
    if wanted:
        rows = [r for r in rows if wanted in " ".join(filter(None, (r["code"], r["title"], r["detail"], r["place"]))).lower()]
    return sorted(rows, key=lambda r: (
        r["code"].lower() != wanted, not r["code"].lower().startswith(wanted), route is not None and r["route_uid"] != route,
        (r["place"] or "").startswith(("Waiting", "Ends")), _natural(r["code"]), r["detail"]))


# ---------------------------------------------------------------- one vehicle, part by part

def _bus_parts(bus: dict) -> dict:
    ridden = 0.0 if bus["parked"] else 0.5 if bus["progress"] is None else bus["progress"]
    weights = np.array([start + (later - start) * ridden for *_, start, later in cfg.BUS_ZONES])
    parts = [{"id": f"{row}-{side}".lower(), "label": f"{row} {side}", "row": row, "side": side,
              "coach_type": "Bus zone", "measurement_status": "ESTIMATED", **crowd_value(pct)}
             for (row, side, *_), pct in zip(cfg.BUS_ZONES, spread(bus["pct"], weights))]
    best = min(range(len(parts)), key=lambda i: parts[i]["pct"])
    return {"parts": parts, "best": parts[best]["id"], "where": BUS_ADVICE[parts[best]["row"], parts[best]["side"]],
            "open_to_all": None}


def _train_parts(db: Session, mode: str, train: RunningTrain, load_pct: float) -> dict:
    trip, centres = train.trip, coach_centres(mode)
    parts = [{"id": f"coach-{i}", "label": f"Coach {i}", "row": None, "side": None,
              "coach_type": "Unverified coach category", "measurement_status": "ESTIMATED", **crowd_value(pct)}
             for i, pct in enumerate(spread(load_pct, train_weights(db, mode, trip, train.leg)), 1)]
    order = sorted(range(len(parts)), key=lambda i: parts[i]["pct"])
    best = order[0]
    # Women's coaches are at an end of the train, so also name the best coach that anyone can use.
    anyone = next(i for i in order if 0 < i < len(parts) - 1)

    station = nice_name(trip.calls[train.boards_at].stop.name)
    if train.boards_at == len(trip.calls) - 1:
        where = f"The train ends at {station}, so this is for riders already on it."
    else:
        third = ("front", "middle", "back")[min(2, best * 3 // len(parts))]
        where = f"At {station}, wait at the {third} of the platform."
        near = min(_entrance_offsets(db, mode, trip, train.boards_at), key=lambda e: abs(e[0] - centres[best]), default=None)
        if near and near[1].name:
            where += f" {near[1].name} is the closest."
    return {"parts": parts, "best": parts[best]["id"], "where": where,
            "open_to_all": parts[anyone]["id"] if anyone != best else None}


def coach_xray(db: Session, mode: str, q: str, vehicle: str | None, route: str | None, horizon_minutes: int, scenario: str) -> dict:
    """The vehicles that match the search, and the chosen one part by part (the first match when none is chosen)."""
    _, when, cond = shown_moment(db, horizon_minutes, scenario)
    if mode == "bus":
        buses = recent_buses(db, when, cond)
        rows = _list_buses(buses)
    else:
        rows, trains = _list_trains(db, mode, when, cond)
    listed = _matching(rows, q, route)
    chosen = next((r for r in rows if r["id"] == vehicle), None) or next(iter(listed), None)

    selected = None
    if chosen:
        parts = (_bus_parts(next(b for b in buses if b["id"] == chosen["id"])) if mode == "bus"
                 else _train_parts(db, mode, trains[chosen["id"]], chosen["pct"]))
        selected = {**chosen, **parts}
    return {"mode": mode, "shown_time": when.isoformat(), "total": len(listed), "vehicles": listed[:cfg.XRAY_LIST_LIMIT],
            "selected": selected, "measurement_status": "ESTIMATED"}
