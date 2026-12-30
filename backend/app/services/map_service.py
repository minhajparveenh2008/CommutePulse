"""Everything the Crowd Map draws, one transport mode at a time.

Buses:  real GPS fixes (reclaim.city). Between fixes the map moves each bus on along its route.
Trains: no live train GPS is published in Chennai. Metro and suburban trains move by their real timetable and are
        labelled that way.
Crowd:  always a forecast, never a passenger count.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import logging
import sqlite3
import threading

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models.entities import Route, RouteShape, Stop, VehicleObservation, EtmTripState
from app.services.map_geometry import LonLat, Track, distance_m, path_length, rounded, simplified, without_kinks
from data_pipeline.timetable import TIMETABLE_PATH, ensure_timetable, read_shapes
from data_pipeline.validators.geo_time import IST
from intelligence.config import settings as cfg
from intelligence.load_guard.router import trip_conditions
from intelligence.predictions.crowd_pressure import classify_crowd_level
from intelligence.predictions.service_load import (
    Conditions, bus_hour_load, gap_factors, position_factor, service_load_pct,
)

logger = logging.getLogger("commutepulse.map")

RAIL_MODES = ("metro", "suburban_train")
METRO_COLORS = {"Blue": "#2563EB", "Green": "#16A34A"}
# Suburban branches by the terminus codes in the train name (for example "MSB-TBM")
BRANCHES = (
    ("South Line", "#7C3AED", {"TBM", "CGL", "TMLP", "GI"}),
    ("West Line", "#DB2777", {"TRL", "AJJ", "TRT", "PTMS", "AVD", "KBT"}),
    ("North Line", "#0891B2", {"GPD", "SPE", "ENR"}),
    ("MRTS", "#B45309", {"STM", "VLCY"}),
)
BUS_LINE_COLORS = ("#7C3AED", "#DB2777", "#0891B2", "#2563EB", "#16A34A", "#B45309", "#9333EA", "#0F766E", "#BE185D",
                   "#4338CA", "#65A30D", "#C2410C")

_CACHE: dict[tuple, object] = {}
_LOCKS: dict[tuple, threading.RLock] = {}
_LAST_BUSES: dict[tuple, list[dict]] = {}
_REFRESHING: set[tuple] = set()   # bus lists being prepared in the background
_RAIL_CROWD: dict[tuple, tuple[dict, dict]] = {}   # by hour


@dataclass(frozen=True)
class Call:
    stop: Stop
    arrive: int   # minutes after midnight
    depart: int


@dataclass(frozen=True)
class RailTrip:
    key: str
    route_uid: str
    code: str
    line: str
    color: str
    towards: str
    days: str
    calls: tuple[Call, ...]


def _lock(key: tuple) -> threading.RLock:
    """One lock per item, so preparing a rush hour never holds up someone who wants the map now."""
    return _LOCKS.setdefault(key, threading.RLock())


def cached(key: tuple, build):
    """Shapes and timetables never change while the app runs, so each is built once."""
    with _lock(key):
        if key not in _CACHE:
            _CACHE[key] = build()
        return _CACHE[key]


def crowd_value(pct: float) -> dict:
    """The number shown and its level always agree, so the level comes from the rounded number."""
    shown = round(pct)
    return {"pct": shown, "level": classify_crowd_level(shown)}


def stop_point(stop: Stop) -> LonLat:
    return stop.longitude, stop.latitude


def nice_name(name: str) -> str:
    """Station names arrive in capitals: "CHENNAI EGMORE" -> "Chennai Egmore"."""
    return name.title().replace("'S", "'s") if name.isupper() else name


# ---------------------------------------------------------------- shapes

def _stored_shapes(db: Session, mode: str) -> dict[str, list[list[LonLat]]]:
    """Thinned shapes from the main database, used when the original download is missing."""
    lines: dict[str, dict[str, list[LonLat]]] = defaultdict(lambda: defaultdict(list))
    for route, shape, lon, lat in db.execute(
        select(RouteShape.route_uid, RouteShape.shape_uid, RouteShape.longitude, RouteShape.latitude)
        .where(RouteShape.transport_mode == mode).order_by(RouteShape.shape_uid, RouteShape.pt_sequence)
    ):
        lines[route][shape].append((lon, lat))
    return {route: list(shapes.values()) for route, shapes in lines.items()}


def _tracks(db: Session, mode: str) -> dict[str, list[Track]]:
    """Route shapes of a mode, grouped by route, longest first."""
    def build():
        lines = read_shapes(mode) or _stored_shapes(db, mode)
        tracks: dict[str, list[Track]] = {}
        for route, shapes in lines.items():
            clean = [[p for p, before in zip(line, [None, *line]) if p != before] for line in shapes]
            tracks[route] = [Track(np.array(line)) for line in clean if len(line) > 1]
        for shapes in tracks.values():
            shapes.sort(key=lambda t: -t.length)
        return {route: shapes for route, shapes in tracks.items() if shapes}
    return cached(("tracks", mode), build)


def _rail_tracks(db: Session, mode: str) -> list[Track]:
    """Each different piece of railway once. The feed repeats the same shape for almost every train."""
    def build():
        different = {np.round(t.lonlat, 5).tobytes(): t for shapes in _tracks(db, mode).values() for t in shapes}
        return list(different.values())
    return cached(("rail tracks", mode), build)


def rail_path(db: Session, mode: str, a: Stop, b: Stop) -> list[LonLat]:
    """Track between two stations: the shortest fitting piece of any shape, or a straight line if none fits."""
    def build():
        start, end = stop_point(a), stop_point(b)
        direct, best = distance_m(start, end), None
        for track in _rail_tracks(db, mode):
            (s1, off1), (s2, off2) = track.project(start), track.project(end)
            if max(off1, off2) > cfg.MAP_STATION_SNAP_M or not direct * 0.7 <= abs(s2 - s1) <= direct * 1.8 + 200:
                continue
            score = abs(s2 - s1) + 3 * (off1 + off2)
            if best is None or score < best[0]:
                best = score, track.cut(s1, s2)
        return without_kinks(best[1], cfg.MAP_KINK_TURN_DEG, cfg.MAP_KINK_LEG_M) if best else [start, end]
    return cached(("piece", mode, stop_point(a), stop_point(b)), build)


# ---------------------------------------------------------------- rail timetable

def _branch(name: str) -> tuple[str, str]:
    ends = set(name.upper().replace(" ", "").split("-"))
    return next(((label, color) for label, color, codes in BRANCHES if ends & codes), ("Suburban", "#7C3AED"))


def _rail_trips(db: Session, mode: str) -> list[RailTrip]:
    def build():
        ensure_timetable()
        stops = {s.stop_uid: s for s in db.scalars(select(Stop).where(Stop.transport_mode == mode))}
        db.expunge_all()   # plain read-only objects from here on
        con = sqlite3.connect(f"file:{TIMETABLE_PATH.as_posix()}?mode=ro", uri=True)
        try:
            heads = con.execute(
                "SELECT id, route_uid, route_code, route_name, days FROM trips WHERE mode = ?", (mode,)).fetchall()
            calls: dict[int, list[Call]] = defaultdict(list)
            for trip, uid, arr, dep in con.execute(
                "SELECT c.trip, c.stop_uid, c.arr, c.dep FROM trips t CROSS JOIN calls c ON c.trip = t.id "
                "WHERE t.mode = ? ORDER BY c.trip, c.seq", (mode,)
            ):
                if uid in stops:
                    calls[trip].append(Call(stops[uid], arr, dep))
        finally:
            con.close()

        trips, seen = [], set()
        for trip, route, code, name, days in heads:
            ride = tuple(calls[trip])
            if len(ride) < 2:
                continue
            same = (route, days, ride[0].depart, ride[0].stop.name, ride[-1].stop.name)
            if same in seen:   # the feed repeats some trips
                continue
            seen.add(same)
            if mode == "metro":
                line = code.split()[0]
                label, color = f"{line} Line", METRO_COLORS.get(line, "#2563EB")
            else:
                label, color = _branch(name)
            trips.append(RailTrip(f"{trip}", route, code, label, color, nice_name(ride[-1].stop.name), days, ride))

        return _name_by_corridor(trips) if mode == "metro" else trips
    return cached(("trips", mode), build)


def _name_by_corridor(trips: list[RailTrip]) -> list[RailTrip]:
    """Some metro trips carry the other line's name in the feed. The line most trains use on the same track is right."""
    def pairs(trip: RailTrip):
        return [frozenset((a.stop.name, b.stop.name)) for a, b in zip(trip.calls, trip.calls[1:])]

    votes: dict[frozenset, Counter] = defaultdict(Counter)
    for trip in trips:
        for pair in pairs(trip):
            votes[pair][trip.line, trip.color] += 1
    named = []
    for trip in trips:
        line, color = Counter(votes[p].most_common(1)[0][0] for p in pairs(trip)).most_common(1)[0][0]
        named.append(replace(trip, line=line, color=color))
    return named


def _segments(db: Session, mode: str) -> dict[str, dict]:
    """Track pieces between neighbouring stations, so each can glow in its own crowd colour."""
    def build():
        pairs: dict[tuple[str, str], tuple[Stop, Stop]] = {}
        stations: dict[str, LonLat] = {}
        votes: dict[tuple[str, str], Counter] = defaultdict(Counter)
        for trip in _rail_trips(db, mode):
            for call in trip.calls:
                stations.setdefault(call.stop.name, stop_point(call.stop))
            for a, b in zip(trip.calls, trip.calls[1:]):
                key = tuple(sorted((a.stop.name, b.stop.name)))
                pairs.setdefault(key, (a.stop, b.stop))
                votes[key][trip.line, trip.color] += 1
        out = {}
        for (n1, n2), (a, b) in pairs.items():
            path = rail_path(db, mode, a, b)
            track = Track(np.array(path))
            skipped = False   # a fast train passes stations that slower trains stop at
            for name, point in stations.items():
                if name in (n1, n2):
                    continue
                s, off = track.project(point)
                if off < 120 and 250 < s < track.length - 250:
                    skipped = True
                    break
            if not skipped:
                line, color = votes[n1, n2].most_common(1)[0][0]
                out[f"{n1}|{n2}"] = {"path": path, "line": line, "color": color, "a": a, "b": b}
        return out
    return cached(("segments", mode), build)


# ---------------------------------------------------------------- static network

def _feature(geometry: str, coordinates, **properties) -> dict:
    return {"type": "Feature", "geometry": {"type": geometry, "coordinates": coordinates}, "properties": properties}


def map_network(db: Session, mode: str) -> dict:
    """Route lines and stops as GeoJSON."""
    def build():
        lines, stops = [], []
        if mode == "bus":
            tracks = _tracks(db, "bus")
            for i, route in enumerate(db.scalars(
                select(Route).where(Route.transport_mode == "bus").order_by(Route.short_name))):
                if route.route_uid in tracks:
                    path = [tuple(p) for p in tracks[route.route_uid][0].lonlat]
                    lines.append(_feature(
                        "LineString", rounded(simplified(path, 3.0)), id=route.route_uid, code=route.short_name, name=route.long_name,
                        color=BUS_LINE_COLORS[i % len(BUS_LINE_COLORS)], lane=i % 7 - 3))
        else:
            for key, seg in _segments(db, mode).items():
                lines.append(_feature("LineString", rounded(seg["path"]), id=key, code=seg["line"],
                                      name=seg["line"], color=seg["color"], lane=0))
        seen = set()
        for stop in db.scalars(select(Stop).where(Stop.transport_mode == mode).order_by(Stop.name, Stop.stop_uid)):
            name = stop.name.lower()
            # Metro lists every platform and entrance; a bus stop name can repeat for the two sides of a road.
            key = name if mode != "bus" else (name, round(stop.latitude, 4), round(stop.longitude, 4))
            if "entrance" in name or key in seen:
                continue
            seen.add(key)
            stops.append(_feature("Point", [round(stop.longitude, 5), round(stop.latitude, 5)],
                                  uid=stop.stop_uid, name=nice_name(stop.name)))
        return {
            "mode": mode,
            "lines": {"type": "FeatureCollection", "features": lines},
            "stops": {"type": "FeatureCollection", "features": stops},
        }
    return cached(("network", mode), build)


# ---------------------------------------------------------------- buses

def _latest_fixes(db: Session, newest: datetime | None) -> dict[str, list]:
    """Newest GPS fix of every bus, with the one before it."""
    if newest is None:
        return {}
    v = VehicleObservation
    rows = db.execute(
        select(v.vehicle_uid, v.route_uid, v.longitude, v.latitude, v.bearing, v.source_timestamp)
        .where(v.source_timestamp >= newest - timedelta(minutes=2 * cfg.MAP_GPS_WINDOW_MIN))
        .order_by(v.source_timestamp.desc())
    )
    shown_from = newest - timedelta(minutes=cfg.MAP_GPS_WINDOW_MIN)
    fixes: dict[str, list] = defaultdict(list)
    for row in rows:
        if row.vehicle_uid not in fixes and row.source_timestamp < shown_from:
            continue
        kept = fixes[row.vehicle_uid]
        if len(kept) < 2 and (not kept or kept[-1].source_timestamp != row.source_timestamp):
            kept.append(row)
    return fixes


def _on_route(tracks: list[Track], here: LonLat, before: LonLat, bearing: float | None):
    """(track number, metres along before, metres along now) on the shape the bus is really driving, or None."""
    best = None
    for i, track in enumerate(tracks):
        (now_s, off), (old_s, old_off) = track.project(here), track.project(before)
        if off > cfg.MAP_ON_ROUTE_M:
            continue
        moved = now_s - old_s
        if abs(moved) < 15 and bearing is not None:   # standing still: compare the compass heading instead
            (x1, y1), (x2, y2) = track.at(max(0, now_s - 20)), track.at(min(track.length, now_s + 20))
            heading = np.degrees(np.arctan2(x2 - x1, y2 - y1)) % 360
            wrong_way = abs((heading - bearing + 180) % 360 - 180) > 90
        else:
            wrong_way = moved < 0
        score = off + (500 if wrong_way else 0)
        if best is None or score < best[0]:
            best = score, i, old_s if old_off <= cfg.MAP_ON_ROUTE_M else now_s, now_s
    return best[1:] if best else None


def _free_motion(before: LonLat, here: LonLat, seconds: float) -> dict:
    """A bus away from its mapped route: glide from the report before to the last one, then wait."""
    moved = distance_m(before, here)
    return {"path": rounded([before, here]), "start": round(moved), "on_road": False,
            "speed": round(min(moved / max(20.0, seconds), cfg.MAP_BUS_MAX_KMH / 3.6), 1), "parked": moved < cfg.MAP_PARKED_MOVE_M}


def _road_motion(track: Track, old_s: float, now_s: float, moved: float, seconds: float, hour: int) -> dict:
    """A bus on its route: the road around its last report, and how fast to move it on from there."""
    typical = cfg.BUS_SPEED_KMH_BY_HOUR[hour] / 3.6
    along = abs(now_s - old_s)
    trusted = seconds >= 20 and along < 2 * moved + 60   # loops can project onto the wrong lap
    own = min(along / seconds, cfg.MAP_BUS_MAX_KMH / 3.6) if trusted else typical
    at_end = min(now_s, track.length - now_s) < cfg.MAP_TERMINUS_M
    speed = max(typical, (own + typical) / 2)   # the city average already includes stops and signals
    behind, ahead = max(0.0, now_s - cfg.MAP_BUS_BEHIND_M), min(track.length, now_s + speed * cfg.MAP_BUS_AHEAD_S)
    return {"path": rounded(simplified(track.cut(behind, ahead), 4.0)), "start": round(now_s - behind), "on_road": True,
            "speed": round(speed, 1), "parked": at_end and moved < cfg.MAP_PARKED_MOVE_M}


def live_buses(db: Session, when: datetime, cond: Conditions) -> tuple[datetime | None, list[dict]]:
    """Every tracked bus with its forecast. Reused until new GPS data arrives, however many people watch the map."""
    newest = db.scalar(select(func.max(VehicleObservation.source_timestamp)))
    etm_updated = db.scalar(select(func.max(EtmTripState.updated_at)))
    key = (newest, etm_updated, when.date(), when.hour, cond.scenario, round(cond.rain_mm))
    with _lock(("buses", when.hour)):
        buses = _LAST_BUSES.get(key)
        if buses is None:
            buses = _build_buses(db, newest, when, cond)
            _LAST_BUSES[key] = buses
            for old in list(_LAST_BUSES):   # replaced by this list, or left over from an earlier hour
                if old != key and (old[2:] == key[2:] or (old[0] and newest and newest - old[0] > timedelta(hours=12))):
                    _LAST_BUSES.pop(old, None)
        return newest, buses


def recent_buses(db: Session, when: datetime, cond: Conditions) -> list[dict]:
    """Like live_buses, but never waits for a refresh: the list from the GPS report before is given meanwhile."""
    same = (when.date(), when.hour, cond.scenario, round(cond.rain_mm))
    known = next(((key, buses) for key, buses in list(_LAST_BUSES.items()) if key[2:] == same), None)
    if known is None:
        return live_buses(db, when, cond)[1]
    if same not in _REFRESHING:
        _REFRESHING.add(same)
        threading.Thread(target=_refresh_buses, args=(same, when, cond), daemon=True).start()
    return known[1]


def _refresh_buses(same: tuple, when: datetime, cond: Conditions) -> None:
    try:
        with SessionLocal() as db:
            live_buses(db, when, cond)
    except Exception:   # The older list stays in use and the next request tries again.
        logger.exception("Could not refresh the buses")
    finally:
        _REFRESHING.discard(same)


def etm_trip_crowd_pct(db: Session, bus_id: str, forecast_pct: float) -> float:
    state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == bus_id))
    return float(state.occupancy_pct) if state is not None else float(forecast_pct)


def buses_on_map(db: Session) -> int:
    """Buses that reported within the map's time window, so the header and the map show the same number."""
    seen = VehicleObservation.source_timestamp
    newest = db.scalar(select(func.max(seen)))
    if newest is None:
        return 0
    recent = seen >= newest - timedelta(minutes=cfg.MAP_GPS_WINDOW_MIN)
    return db.scalar(select(func.count(func.distinct(VehicleObservation.vehicle_uid))).where(recent)) or 0


def _build_buses(db: Session, newest: datetime | None, when: datetime, cond: Conditions) -> list[dict]:
    fixes = _latest_fixes(db, newest)
    tracks = _tracks(db, "bus")
    routes = cached(("routes",), lambda: {
        uid: (code, name) for uid, code, name in db.execute(
            select(Route.route_uid, Route.short_name, Route.long_name).where(Route.transport_mode == "bus"))})
    busiest = bus_hour_load(when, cond.rain_mm) * cfg.WHAT_IF_LOAD_FACTOR.get(cond.scenario, 1.0)

    when_seen = newest or when
    buses, runs = [], defaultdict(list)
    for uid, seen in fixes.items():
        now, old = seen[0], seen[-1]
        here, before = (now.longitude, now.latitude), (old.longitude, old.latitude)
        seconds = (now.source_timestamp - old.source_timestamp).total_seconds()
        code, name = routes.get(now.route_uid, (None, None))
        bus = {
            "id": uid, "route_uid": now.route_uid, "code": code or (now.route_uid or "").split(":")[-1] or None,
            "name": name, "bearing": now.bearing, **_free_motion(before, here, seconds),
            "progress": None,
            "seen_at": now.source_timestamp.replace(tzinfo=IST).isoformat(), "place": position_factor(0.25, 0.75), "gap": 1.0,
        }
        shapes = tracks.get(now.route_uid, [])
        spot = _on_route(shapes, here, before, now.bearing)
        if spot:
            i, old_s, now_s = spot
            bus.update(_road_motion(shapes[i], old_s, now_s, distance_m(before, here), seconds, when_seen.hour))
            share = now_s / max(1.0, shapes[i].length)
            bus["progress"] = round(share, 2)
            bus["place"] = max(cfg.POSITION_FACTOR_MIN, 4 * share * (1 - share))
            runs[now.route_uid, i].append((now_s, bus))
        buses.append(bus)

    # Queue build-up: riders keep arriving, so a bus far behind the one in front collects more of them.
    for run in runs.values():
        run.sort(key=lambda item: -item[0])
        for (_, bus), gap in zip(run, gap_factors([round(run[0][0] - s) for s, _ in run])):
            bus["gap"] = gap
    for bus in buses:
        pct = min(cfg.MAX_LOAD_PCT, busiest * bus.pop("place") * bus.pop("gap"))
        pct = etm_trip_crowd_pct(db, bus["id"], pct)
        bus.update(crowd_value(pct))
    return buses


# ---------------------------------------------------------------- trains

def _timed_path(db: Session, mode: str, trip: RailTrip, midnight: float) -> list[list[float]]:
    """[lon, lat, epoch seconds] along the whole trip, with a short stand at every station."""
    calls, out = trip.calls, []
    leaves = calls[0].depart * 60.0
    for a, b in zip(calls, calls[1:]):
        piece = rail_path(db, mode, a.stop, b.stop)
        reaches = max(b.arrive * 60.0, leaves + 40)   # whole-minute times can repeat for close stations
        total, done = max(1.0, path_length(piece)), 0.0
        for i, point in enumerate(piece):
            if i:
                done += distance_m(piece[i - 1], point)
            out.append([round(point[0], 5), round(point[1], 5), round(midnight + leaves + (reaches - leaves) * done / total)])
        leaves = max(b.depart * 60.0, reaches + cfg.MAP_STATION_STOP_S)
    return out


def _train_gaps(db: Session, mode: str, weekday: int) -> dict[tuple[str, str], float]:
    """Queue build-up for every train at every station: how long after the train before it does it leave?"""
    def build():
        departures: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
        for trip in _rail_trips(db, mode):
            if trip.days[weekday] == "1":
                for a, b in zip(trip.calls, trip.calls[1:]):
                    departures[a.stop.name, b.stop.name].append((a.depart, trip.key))
        gaps = {}
        for (board, _), leaving in departures.items():
            leaving.sort()
            for i, (_, key) in enumerate(leaving):
                first = max(0, i - cfg.MAP_GAP_NEIGHBOURS)
                around = [minute for minute, _ in leaving[first:i + cfg.MAP_GAP_NEIGHBOURS + 1]]
                gaps[key, board] = gap_factors(around)[i - first]
        return gaps
    return cached(("gaps", mode, weekday), build)


def leg_loads(db: Session, mode: str, trip: RailTrip, day: datetime, cond: Conditions) -> list[float]:
    """Forecast load between each pair of stations of one train, by the same rule as the trip planner."""
    gaps, last = _train_gaps(db, mode, day.weekday()), len(trip.calls) - 1
    return [service_load_pct(db, mode, a.stop, b.stop, a.depart, cond, gaps[trip.key, a.stop.name], i / last, (i + 1) / last)
            for i, (a, b) in enumerate(zip(trip.calls, trip.calls[1:]))]


def trips_running(db: Session, mode: str, when: datetime) -> Iterator[tuple[str, RailTrip, datetime]]:
    """(id, trip, its service day) of every train that is out at this time, or about to start."""
    for days_back in (0, 1):   # trips after midnight belong to the day before
        day = (when - timedelta(days=days_back)).replace(hour=0, minute=0, second=0, microsecond=0)
        minute = (when - day).total_seconds() / 60
        for trip in _rail_trips(db, mode):
            first, last = trip.calls[0].depart, trip.calls[-1].arrive
            if trip.days[day.weekday()] == "1" and first - cfg.MAP_TRAIN_LOOKAHEAD_MIN <= minute <= last + 1:
                yield f"{mode}:{trip.key}:{day:%d}", trip, day


def running_trains(db: Session, mode: str, when: datetime, cond: Conditions) -> list[dict]:
    trains = []
    for uid, trip, day in trips_running(db, mode, when):
        midnight = day.timestamp()
        trains.append({
            "id": uid, "route_uid": trip.route_uid, "code": trip.code, "name": trip.line, "color": trip.color,
            "towards": trip.towards, "from": nice_name(trip.calls[0].stop.name),
            "track": _timed_path(db, mode, trip, midnight),
            "legs": [{"until": round(midnight + b.arrive * 60), "next": nice_name(b.stop.name), **crowd_value(pct)}
                     for b, pct in zip(trip.calls[1:], leg_loads(db, mode, trip, day, cond))],
        })
    return trains


def _rail_crowd(db: Session, mode: str, when: datetime, cond: Conditions) -> tuple[dict, dict]:
    """Forecast per track piece and per station: the average train of this hour, in the busier direction."""
    def build():
        day = when.replace(hour=0, minute=0, second=0, microsecond=0)
        loads: dict[tuple[str, str], list[float]] = defaultdict(list)
        for trip in _rail_trips(db, mode):
            if trip.days[day.weekday()] != "1" or not trip.calls[0].depart < (when.hour + 1) * 60 or trip.calls[-1].arrive < when.hour * 60:
                continue
            for a, b, pct in zip(trip.calls, trip.calls[1:], leg_loads(db, mode, trip, day, cond)):
                if a.depart // 60 == when.hour:
                    loads[a.stop.name, b.stop.name].append(pct)
        segments, stations = {}, {}
        for key, seg in _segments(db, mode).items():
            a, b = seg["a"].name, seg["b"].name
            both = [sum(found) / len(found) for found in (loads.get((a, b)), loads.get((b, a))) if found]
            if not both:
                continue   # no train in this hour
            segments[key] = crowd_value(max(both))
            for name in (nice_name(a), nice_name(b)):
                if name not in stations or stations[name]["pct"] < segments[key]["pct"]:
                    stations[name] = segments[key]
        return segments, stations

    key = (mode, when.date(), when.hour, cond.scenario, round(cond.rain_mm))
    with _lock(("rail crowd", mode, when.hour)):
        found = _RAIL_CROWD.get(key)
        if found is None:
            if len(_RAIL_CROWD) > 60:
                _RAIL_CROWD.clear()
            found = _RAIL_CROWD[key] = build()
        return found


def shown_moment(db: Session, horizon_minutes: int, scenario: str) -> tuple[datetime, datetime, Conditions]:
    """(now, the time being shown, the conditions its forecast uses)."""
    now = datetime.now(IST)
    when = now + timedelta(minutes=horizon_minutes)
    rain = trip_conditions(db, now, scenario, now).rain_mm
    return now, when, Conditions(day=when, rain_mm=rain, scenario=scenario)


def map_live(
    db: Session,
    mode: str,
    horizon_minutes: int,
    scenario: str,
    route_uid: str | None = None,
    route_uids: list[str] | None = None,
    service_code: str | None = None,
    service_codes: list[str] | None = None,
) -> dict:
    """Moving vehicles and crowd colours for one mode, now or at another time today."""
    now, when, cond = shown_moment(db, horizon_minutes, scenario)
    body: dict = {"mode": mode, "server_time": now.timestamp(), "shown_time": when.timestamp(),
                  "horizon_minutes": horizon_minutes, "vehicles": [], "trains": [], "segments": {}, "stations": {}}
    selected_route_uids = list(dict.fromkeys([*(route_uids or []), *([route_uid] if route_uid else [])]))
    selected_service_codes = list(dict.fromkeys([*(service_codes or []), *([service_code] if service_code else [])]))
    if mode == "bus":
        if horizon_minutes:   # another time: a forecast from the GPS report before is just as good, and instant
            newest, body["vehicles"] = db.scalar(select(func.max(VehicleObservation.source_timestamp))), recent_buses(db, when, cond)
        else:
            newest, body["vehicles"] = live_buses(db, when, cond)
        if selected_route_uids or selected_service_codes:
            body["vehicles"] = [
                vehicle for vehicle in body["vehicles"]
                if (vehicle.get("route_uid") in selected_route_uids)
                or (vehicle.get("code") in selected_service_codes)
            ]
        age = (now - newest.replace(tzinfo=IST)).total_seconds() if newest else None
        fresh = age is not None and age < cfg.MAP_GPS_LIVE_S
        if route_uid or service_code:
            body["selected_route_uid"] = route_uid
            body["selected_service_code"] = service_code
        return {**body, "tracking": "gps" if fresh else "last_known",
                "last_update": newest.replace(tzinfo=IST).isoformat() if newest else None,
                "note": (
                    "Journey-specific view: showing only the selected bus route. Live GPS positions are from reclaim.city."
                    if route_uid or service_code
                    else "Live GPS positions from reclaim.city. Colours are crowd forecasts, not passenger counts."
                ) if fresh else (
                    "Journey-specific view: selected bus uses last known GPS positions."
                    if route_uid or service_code
                    else "Live GPS is not reachable, so these are the last known positions."
                )}
    body["trains"] = running_trains(db, mode, when, cond)
    if selected_route_uids or selected_service_codes:
        body["trains"] = [
            train for train in body["trains"]
            if (train.get("route_uid") in selected_route_uids)
            or (train.get("code") in selected_service_codes)
        ]
    if route_uid or service_code:
        body["selected_route_uid"] = route_uid
        body["selected_service_code"] = service_code
        body["note"] = "Journey-specific view: showing only the selected route/service. Movement is timetable-estimated unless the feed says otherwise."
    body["segments"], body["stations"] = _rail_crowd(db, mode, when, cond)
    return {**body, "tracking": "timetable", "last_update": None,
            "note": "No live train GPS is published in Chennai, so trains move by the timetable."}


def prepare_maps() -> None:
    """Builds every mode's map when the server starts, so the first visitor does not wait for it."""
    try:
        with SessionLocal() as db:
            modes = ("bus", "metro", "suburban_train")
            for mode in modes:
                map_network(db, mode)
                map_live(db, mode, 0, "normal")
            now = datetime.now(IST)
            for minute in cfg.MAP_RUSH_MINUTES:
                for mode in modes:
                    map_live(db, mode, minute - now.hour * 60 - now.minute, "normal")
    except Exception:  # The map is then built on the first visit instead.
        logger.exception("Could not prepare the crowd maps")
