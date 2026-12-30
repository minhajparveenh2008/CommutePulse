from __future__ import annotations
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from math import atan2, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models.entities import AlertRecord, Route, Stop, StopTime, Trip, WeatherObservation
from data_pipeline.timetable import Service, find_metro_services, find_services
from intelligence.config import settings as cfg
from intelligence.predictions.crowd_pressure import classify_crowd_level
from intelligence.predictions.service_load import Conditions, gap_factors, service_load_pct

IST = ZoneInfo("Asia/Kolkata")

_STABILITY_CACHE: dict[tuple, tuple[str, str]] = {}
STABILITY_HYSTERESIS_DELTA = 0.03
INVALID_SUBURBAN_STOP_NAMES = {"koyambedu", "sholinganallur", "alandur"}

STOP_SEARCH_ALIASES: dict[str, list[str]] = {
    "chennai central": ["Chennai Central", "M.G.R. Central", "CHENNAI CENTRAL"],
    "chennai beach": ["Chennai Beach", "CHENNAI BEACH", "Beach Station"],
    "tambaram": ["Tambaram"],
    "guindy": ["Guindy"],
    "egmore": ["Egmore"],
    "alandur": ["Alandur"],
    "airport": ["Airport", "Meenambakkam"],
    "t.nagar": ["T.Nagar", "T. Nagar", "Thyagaraya", "Thiyagaraya", "Mambalam"],
    "velachery": ["Velachery"],
    "broadway": ["Broadway"],
}


def resolve_stops_by_name(db: Session, query: str, mode_filter: str = "all", limit: int = 40) -> list[Stop]:
    clean = query.strip()
    if not clean:
        return []
    key = clean.lower()
    terms = STOP_SEARCH_ALIASES.get(key, [clean])
    if clean not in terms:
        terms = [clean, *terms]
    cond = or_(*[Stop.name.ilike(f"%{t}%") for t in terms])
    stmt = select(Stop).where(cond)
    if mode_filter and mode_filter != "all":
        stmt = stmt.where(Stop.transport_mode == mode_filter)
    rows = db.scalars(stmt.limit(limit)).all()
    if mode_filter == "suburban_train":
        rows = [stop for stop in rows if stop.name.strip().lower() not in INVALID_SUBURBAN_STOP_NAMES]
    # Prefer concise exact/station matches over entrance gates
    rows_sorted = sorted(
        rows,
        key=lambda s: (
            "entrance" in s.name.lower(),
            s.name.lower() != key,
            len(s.name),
        ),
    )
    return rows_sorted


def find_direct_corridor_matches(
    db: Session,
    origin: str,
    destination: str,
    mode_filter: str = "all",
    limit_per_mode: int = 20,
) -> list[dict]:
    """Finds verified direct GTFS routes where an origin stop precedes destination stop in the same trip."""
    modes = ("suburban_train", "metro", "bus") if mode_filter == "all" else (mode_filter,)
    st1 = aliased(StopTime)
    st2 = aliased(StopTime)
    now_hhmm = datetime.now(IST).strftime("%H:%M:%S")
    results: list[dict] = []

    for m in modes:
        o_stops = resolve_stops_by_name(db, origin, m, limit=30)
        d_stops = resolve_stops_by_name(db, destination, m, limit=30)
        if not o_stops or not d_stops:
            continue

        o_map = {s.stop_uid: s for s in o_stops}
        d_map = {s.stop_uid: s for s in d_stops}

        rows = db.execute(
            select(
                Route,
                Trip,
                st1.stop_uid,
                st2.stop_uid,
                st1.stop_sequence,
                st2.stop_sequence,
                st1.departure_time,
            )
            .join(Trip, Trip.route_uid == Route.route_uid)
            .join(st1, st1.trip_uid == Trip.trip_uid)
            .join(st2, st2.trip_uid == Trip.trip_uid)
            .where(
                Route.transport_mode == m,
                st1.stop_uid.in_(list(o_map.keys())),
                st2.stop_uid.in_(list(d_map.keys())),
                st1.stop_sequence < st2.stop_sequence,
            )
            .order_by(st1.departure_time.asc())
            .limit(1200)
        ).all()

        seen_routes = set()
        # Rank services with upcoming future departures today first, non-entrance stations, closest hop count
        ranked_rows = sorted(
            rows,
            key=lambda r: (
                not (now_hhmm <= (r[6] or "") < "24:00:00"),
                "entrance" in o_map[r[2]].name.lower() or "entrance" in d_map[r[3]].name.lower(),
                origin.lower() not in o_map[r[2]].name.lower(),
                r[6] or "99:99:99",
                int(r[5] - r[4]),
            ),
        )
        for route, trip, o_uid, d_uid, seq1, seq2, _dep_t in ranked_rows:
            if route.route_uid in seen_routes:
                continue
            seen_routes.add(route.route_uid)
            results.append(
                {
                    "route": route,
                    "trip": trip,
                    "origin_stop": o_map[o_uid],
                    "dest_stop": d_map[d_uid],
                    "stop_hops": max(1, int(seq2 - seq1)),
                    "transfers": 0,
                }
            )
            if len(seen_routes) >= limit_per_mode:
                break

    return results


MODES = ("bus", "metro", "suburban_train")
MODE_SHORT = {"bus": "bus", "metro": "metro", "suburban_train": "suburban"}
CAPACITY = {"bus": 72, "metro": 1000, "suburban_train": 2400}   # Same assumptions as the training data
RELIABILITY = {"bus": 0.74, "metro": 0.94, "suburban_train": 0.87}
_STOPS: dict[str, Stop] = {}   # stops never change while the server runs


def hhmm(minute: int) -> str:
    return f"{(minute // 60) % 24:02d}:{minute % 60:02d}"


def _walk_m(a: Stop, b: Stop) -> int:
    p1, p2 = radians(a.latitude), radians(b.latitude)
    h = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(b.longitude - a.longitude) / 2) ** 2
    return round(2 * 6371000 * atan2(sqrt(h), sqrt(max(0.0, 1 - h))))


@lru_cache(maxsize=4096)
def _stop_ids(place: str, mode: str) -> tuple[str, ...]:
    from app.database.session import SessionLocal

    with SessionLocal() as db:
        stops = resolve_stops_by_name(db, place, mode, limit=60)
        for stop in stops:
            db.expunge(stop)
            _STOPS[stop.stop_uid] = stop
    return tuple(s.stop_uid for s in stops)


@lru_cache(maxsize=4096)
def _place_stops(place: str, mode: str) -> tuple[str, ...]:
    """Stops for a place name, plus those a short walk away when the name is a single small stop."""
    named = _stop_ids(place, mode)
    anchors = [_STOPS[uid] for m in MODES for uid in _stop_ids(place, m)]
    if not anchors or len(anchors) > cfg.NEARBY_STOP_MAX_MATCHES:
        return named
    from app.database.session import SessionLocal

    lat, lon, margin = anchors[0].latitude, anchors[0].longitude, 0.01   # about 1 km, narrowed below
    with SessionLocal() as db:
        around = db.scalars(
            select(Stop).where(
                Stop.transport_mode == mode, Stop.latitude.between(lat - margin, lat + margin),
                Stop.longitude.between(lon - margin, lon + margin),
            )
        ).all()
        near = [s for s in around if min(_walk_m(a, s) for a in anchors) <= cfg.NEARBY_STOP_WALK_M]
        for stop in near:
            if stop.stop_uid not in _STOPS:
                db.expunge(stop)
                _STOPS[stop.stop_uid] = stop
    return tuple(dict.fromkeys([*named, *(s.stop_uid for s in near)]))


def _services(origins: list[str], dests: list[str], mode: str, start: int, end: int, day: datetime, by_arrival: bool) -> list[Service]:
    search = find_metro_services if mode == "metro" else find_services
    return search(origins, dests, start, end, day.date(), by_arrival)


def is_crowded(option: dict) -> bool:
    return option["crowd_level"] in cfg.RELIEF_TRIGGER_LEVELS


def _leg_name(mode: str, code: str) -> str:
    return f"Bus {code}" if mode == "bus" else f"Metro {code} Line" if mode == "metro" else f"Train {code}"


def _matching_disruption(db: Session, leg: dict) -> dict:
    route_uid = str(leg.get("route_uid") or "")
    route_code = str(leg.get("route_code") or "")
    rows = db.scalars(
        select(AlertRecord)
        .where(AlertRecord.category.in_((
            "route_disruption",
            "bus_disruption",
            "train_disruption",
            "metro_disruption",
            "significant_delay",
            "route_change",
            "service_status",
        )))
        .order_by(AlertRecord.created_at.desc())
        .limit(100)
    ).all()
    matches = []
    for alert in rows:
        targets = f"{alert.route_uid or ''} {alert.title or ''} {alert.message or ''}".lower()
        if (
            (route_uid and route_uid.lower() in targets)
            or (route_code and len(route_code) >= 2 and route_code.lower() in targets)
        ):
            matches.append({
                "category": alert.category,
                "title": alert.title,
                "severity": alert.severity,
                "source": alert.source,
            })
    return {
        "has_disruption_notice": bool(matches),
        "disruption_notices": matches[:3],
    }


def _leg(db: Session, s: Service, gap: float, cond: Conditions) -> dict:
    board, alight = _STOPS[s.board_uid], _STOPS[s.alight_uid]
    load = service_load_pct(db, s.mode, board, alight, s.depart, cond, gap, s.board_pos, s.alight_pos)
    return {
        "transport_mode": s.mode,
        "route_uid": s.route_uid,
        "route_code": s.route_code,
        "route_name": s.route_name,
        "headsign": s.headsign,
        "board_at": board.name,
        "get_down_at": alight.name,
        "depart": hhmm(s.depart),
        "arrive": hhmm(s.arrive),
        "estimated_occupancy_pct": load,
        "crowd_level": classify_crowd_level(load),
        "time_estimated": s.estimated,
    }


def _connections(
    origin: str, destination: str, pairs: set[tuple[str, str]], start: int, day: datetime, skip_routes: set[str]
) -> list[tuple[Service, Service, str, int]]:
    """One-change trips through the main Chennai hubs, using real departure times for both legs."""
    hubs = [h for h in cfg.TRANSFER_HUBS if h.lower() not in origin.lower() and h.lower() not in destination.lower()]
    hub_of = {uid: h for mode in MODES for h in hubs for uid in _stop_ids(h, mode)}
    first: dict[str, list[Service]] = defaultdict(list)
    second: dict[str, list[Service]] = defaultdict(list)
    for mode in MODES:
        for hub in hubs:
            if any(p[0] == mode for p in pairs):
                first[hub] += _services(list(_place_stops(origin, mode)), list(_stop_ids(hub, mode)), mode,
                                        start, start + cfg.SEARCH_WINDOW_MIN, day, False)
            if any(p[1] == mode for p in pairs):
                second[hub] += _services(list(_stop_ids(hub, mode)), list(_place_stops(destination, mode)), mode,
                                         start, start + cfg.SEARCH_WINDOW_MAX_MIN, day, False)
    found: dict[tuple[str, str], tuple[Service, Service, str, int]] = {}
    for hub in set(hub_of.values()):
        onward = sorted(second[hub], key=lambda s: s.depart)
        for a in first[hub]:
            if a.route_uid in skip_routes:
                continue
            for b in onward:
                if b.depart < a.arrive or (a.mode, b.mode) not in pairs or a.route_uid == b.route_uid:
                    continue
                if b.depart > a.arrive + cfg.TRANSFER_MAX_WAIT_MIN:
                    break
                walk = _walk_m(_STOPS[a.alight_uid], _STOPS[b.board_uid])
                if walk > cfg.TRANSFER_MAX_WALK_M or b.depart < a.arrive + cfg.TRANSFER_BUFFER_MIN + walk / 72:  # 72 m/min
                    continue
                key = (a.route_uid if a.mode == "bus" else a.mode, b.route_uid if b.mode == "bus" else b.mode)
                if key not in found or b.arrive < found[key][1].arrive:
                    found[key] = (a, b, hub, walk)
    return list(found.values())


def find_candidates(
    db: Session, origin: str, destination: str, transport_mode: str, start: int, cond: Conditions,
    weights: tuple[float, float, float, float], threshold: float, batch: int, arrival_by: bool = False,
    window: int = cfg.SEARCH_WINDOW_MIN,
) -> list[dict]:
    """Every direct service and one-change connection near the requested time, each with its own crowd forecast."""
    w_time, w_crowd, w_reliable, w_transfer = weights
    trips: list[tuple[list[dict], int, int, str | None, int | None]] = []   # legs, depart, arrive, hub, walk
    direct_routes: set[str] = set()

    for mode in MODES if transport_mode == "all" else [transport_mode] if transport_mode in MODES else []:
        ids = list(_place_stops(origin, mode)), list(_place_stops(destination, mode))
        lo, hi = (start - window, start) if arrival_by else (start, start + window)
        # Look an hour back as well, so the gap before the first service is known.
        nearby = _services(*ids, mode, lo - 60, hi, cond.day, arrival_by)
        for service, gap in zip(nearby, gap_factors([s.depart for s in nearby])):
            if (service.arrive if arrival_by else service.depart) < lo:
                continue
            direct_routes.add(service.route_uid)
            trips.append(([_leg(db, service, gap, cond)], service.depart, service.arrive, None, None))

    pairs = {
        "all": {(a, b) for a in MODES for b in MODES if not a == b == "suburban_train" and not a == b == "metro"},
        "bus_metro": {("bus", "metro"), ("metro", "bus")},
        "bus_suburban": {("bus", "suburban_train"), ("suburban_train", "bus")},
    }.get(transport_mode)
    if pairs:
        leave = start - 90 if arrival_by else start
        links = [c for c in _connections(origin, destination, pairs, leave, cond.day, direct_routes)
                 if not arrival_by or c[1].arrive <= start]
        durations = [t[2] - t[1] for t in trips] + [c[1].arrive - c[0].depart for c in links]
        if durations:   # drop detours, such as going through the city centre for a trip away from it
            links = [c for c in links if c[1].arrive - c[0].depart <= min(durations) + cfg.CONNECTION_MAX_EXTRA_MIN]
        per_mode: dict[frozenset, int] = defaultdict(int)
        for a, b, hub, walk in sorted(links, key=lambda c: c[1].arrive):
            kind = frozenset((a.mode, b.mode))
            if per_mode[kind] < cfg.CONNECTIONS_PER_MODE:
                per_mode[kind] += 1
                trips.append(([_leg(db, a, 1.0, cond), _leg(db, b, 1.0, cond)], a.depart, b.arrive, hub, walk))

    now_iso = datetime.now(IST).isoformat()
    out = []
    for legs, depart, arrive, hub, walk in trips:
        busiest = max(legs, key=lambda leg: leg["estimated_occupancy_pct"])
        main = next((leg for leg in legs if leg["transport_mode"] != "bus"), legs[0])   # rail leg drives Coach X-Ray
        disruption_evidence = [_matching_disruption(db, leg) for leg in legs]
        disruption_count = sum(int(bool(item["has_disruption_notice"])) for item in disruption_evidence)
        load, change = busiest["estimated_occupancy_pct"], len(legs) - 1
        share = cfg.BUS_REDIRECT_SHARE if busiest["transport_mode"] == "bus" else 1.0
        projected = round(load + batch * share / CAPACITY[busiest["transport_mode"]] * 100, 1)
        fits = projected <= threshold
        travel, wait = arrive - depart, max(0, start - arrive if arrival_by else depart - start)
        reliability = min(RELIABILITY[leg["transport_mode"]] for leg in legs)
        steps = [
            f"Take {_leg_name(leg['transport_mode'], leg['route_code'])} from {leg['board_at']} at "
            f"{'about ' if leg['time_estimated'] else ''}{leg['depart']}, get down at {leg['get_down_at']} ({leg['arrive']})."
            for leg in legs
        ]
        combo = "_".join(sorted({MODE_SHORT[leg["transport_mode"]] for leg in legs})) if change else None
        out.append(
            {
                "route_uid": main["route_uid"],
                "route_code": " + ".join(_leg_name(leg["transport_mode"], leg["route_code"]) for leg in legs) if change else main["route_code"],
                "route_name": " → ".join(leg["route_name"] for leg in legs),
                "transport_mode": main["transport_mode"],
                "combo_mode": "bus_bus" if combo == "bus" else combo,
                "legs": legs,
                "origin_stop_name": legs[0]["board_at"],
                "destination_stop_name": legs[-1]["get_down_at"],
                "transfer_point": hub,
                "walking_distance_m": walk,
                "suggested_departure": hhmm(depart),
                "estimated_arrival": hhmm(arrive),
                "estimated_travel_min": travel,
                "expected_wait_min": wait,
                "transfer_count": change,
                "disruption_count": disruption_count,
                "disruption_status": (
                    "No matching disruption notice found"
                    if disruption_count == 0
                    else f"{disruption_count} matching disruption notice(s) found"
                ),
                "disruption_notices": [
                    notice
                    for evidence in disruption_evidence
                    for notice in evidence["disruption_notices"]
                ],
                "fare_note": "Fare data unavailable in Chennai GTFS feed",
                "crowd_pressure_index": load,
                "estimated_occupancy_pct": load,
                "projected_occupancy_after_redirect_pct": projected,
                "crowd_level": busiest["crowd_level"],
                "objective_score_j": round(
                    w_time * (travel + wait) / 70 + w_crowd * load / 100 + w_reliable * (1 - reliability) + w_transfer * change * 0.5, 4
                ),
                "load_guard_passed": fits,
                "load_guard_note": (
                    f"Room for more riders (about {projected:.0f}% full even if others switch too)."
                    if fits else f"Likely crowded (about {projected:.0f}% full if others switch too)."
                ),
                "measurement_type": "estimated" if cond.scenario == "normal" else "simulated",
                "freshness_status": "ESTIMATED" if cond.scenario == "normal" else "SIMULATED",
                "confidence": 0.7 if main["transport_mode"] != "suburban_train" else 0.6,
                "last_updated": now_iso,
                "explanation": " ".join(steps) + (f" Change at {hub} (about {walk} m walk)." if hub else ""),
                "backup_tip": "",
            }
        )
    return out


def _weights(preference: str, custom: dict | None) -> tuple[float, float, float, float]:
    if custom:
        total = sum(custom.values()) or 1.0
        return tuple(custom[k] / total for k in ("w1_time", "w2_crowd", "w3_reliability", "w4_transfer"))
    return {"fastest": (0.55, 0.20, 0.15, 0.10), "balanced": (0.40, 0.35, 0.15, 0.10)}.get(preference, (0.25, 0.50, 0.15, 0.10))


def _no_service_message(origin: str, destination: str, transport_mode: str) -> str:
    unknown = [p for p in (origin, destination) if not any(_stop_ids(p, m) for m in MODES)]
    if unknown:
        return f"We couldn't find a Chennai stop called {' or '.join(repr(p) for p in unknown)}. Pick a stop from the suggestions."
    label = "" if transport_mode == "all" else transport_mode.replace("_", " + " if transport_mode.startswith("bus_") else " ") + " "
    message = f"No direct or connected {label}service found between {origin} and {destination} around this time."
    return message + (" Try All or another mode." if transport_mode != "all" else "")


def trip_conditions(db: Session, day: datetime, scenario: str, now: datetime) -> Conditions:
    """Current rain only affects today's trips; for other days no rain is assumed."""
    rain = 0.0
    if day.date() == now.date():
        weather = db.scalar(select(WeatherObservation).order_by(WeatherObservation.id.desc()).limit(1))
        rain = float(weather.rainfall_mm or 0.0) if weather else 0.0
    if scenario == "heavy_rain":
        rain = max(rain, 22.0)
    return Conditions(day=day, rain_mm=rain, scenario=scenario)


def compute_smart_recommendations(
    db: Session,
    origin: str,
    destination: str,
    transport_mode: str,
    preference: str,
    departure_time: str,
    horizon_minutes: int,
    load_guard_threshold_pct: float = 65.0,
    redirected_batch_passengers: int = 25,
    weights: dict | None = None,
    scenario: str = "normal",
    arrival_by: bool = False,
    travel_date: str | None = None,
    now: datetime | None = None,
) -> dict:
    """Best service for a trip plus calmer alternatives, from the full timetable and the crowd forecast."""
    now = now or datetime.now(IST)
    w = _weights(preference, weights)
    day = datetime.strptime(travel_date, "%Y-%m-%d").replace(tzinfo=IST) if travel_date else now.replace(hour=0, minute=0, second=0, microsecond=0)
    hour, minute = map(int, departure_time.split(":"))
    start, now_minute = hour * 60 + minute, now.hour * 60 + now.minute
    time_note = None
    if travel_date and day.date() == now.date() and not arrival_by and start < now_minute:
        time_note = f"{departure_time} has already passed today, so these are services from {hhmm(now_minute)}."
        start = now_minute

    cond = trip_conditions(db, day, scenario, now)
    search = dict(
        db=db, origin=origin, destination=destination, transport_mode=transport_mode, start=start, cond=cond, weights=w,
        threshold=load_guard_threshold_pct, batch=redirected_batch_passengers, arrival_by=arrival_by,
    )
    candidates = find_candidates(**search) or find_candidates(**search, window=cfg.SEARCH_WINDOW_MAX_MIN)
    result = {
        "origin": origin,
        "destination": destination,
        "departure_time": departure_time,
        "searched_from": hhmm(start),
        "time_note": time_note,
        "preference": preference,
        "scenario": scenario,
        "weights_used": dict(zip(("w1_time", "w2_crowd", "w3_reliability", "w4_transfer"), (round(x, 3) for x in w))),
        "load_guard_threshold_pct": load_guard_threshold_pct,
        "redirected_batch_evaluated": redirected_batch_passengers,
        "stability_applied": False,
        "stability_note": "Stable recommendation.",
        "stale_data_warnings": [],
    }
    if not candidates:
        return {
            **result,
            "route_available": False,
            "anti_herding_note": "No valid service found connecting both locations in the requested transport mode.",
            "has_viable_alternative": False,
            "honest_status_message": _no_service_message(origin, destination, transport_mode),
            "primary_decision": None,
            "alternatives": [],
            "candidates": [],
        }

    # An uncrowded service (50% or less) always comes before a crowded one.
    candidates.sort(key=lambda c: (
        c["disruption_count"] > 0,
        not c["load_guard_passed"],
        c["objective_score_j"],
        c["expected_wait_min"],
        c["transfer_count"],
    ))
    primary = {**candidates[0], "option_type": "primary"}

    # Keep the same service between refreshes unless another one is clearly better.
    key = (origin.lower(), destination.lower(), preference, transport_mode, str(day.date()), hhmm(start), scenario)
    previous = _STABILITY_CACHE.get(key)
    kept = next((c for c in candidates if previous == (c["route_uid"], c["suggested_departure"])), None)
    if (
        kept and is_crowded(kept) == is_crowded(primary) and kept["load_guard_passed"] == primary["load_guard_passed"]
        and kept["objective_score_j"] - primary["objective_score_j"] < STABILITY_HYSTERESIS_DELTA
        and (kept["route_uid"], kept["suggested_departure"]) != (primary["route_uid"], primary["suggested_departure"])
    ):
        primary = {**kept, "option_type": "primary"}
        result |= {"stability_applied": True, "stability_note": f"Kept {primary['route_code']} steady to avoid flickering suggestions."}
    _STABILITY_CACHE[key] = (primary["route_uid"], primary["suggested_departure"])

    alternatives = calmest_options([c for c in candidates if c["load_guard_passed"]], cfg.MAX_ALTERNATIVES, skip=primary)
    warnings = []
    if any(leg["transport_mode"] != "bus" for c in candidates for leg in c["legs"]):
        warnings.append("Trains have no public live tracking or passenger count: times are from the timetable, crowding is a forecast.")
    if any(leg["time_estimated"] for c in candidates for leg in c["legs"]):
        warnings.append("The published metro timetable leaves out this direction, so train times are estimated from the opposite one.")
    result["stale_data_warnings"] = warnings
    return {
        **result,
        "route_available": True,
        "anti_herding_note": f"Suggestions stay under {load_guard_threshold_pct:.0f}% full, so switching riders do not just move the crowd.",
        "has_viable_alternative": bool(alternatives),
        "honest_status_message": (
            f"{len(alternatives)} other option(s) with space." if alternatives
            else f"No other service on this trip is forecast to stay under {load_guard_threshold_pct:.0f}% full around this time."
        ),
        "primary_decision": primary,
        "alternatives": alternatives,
        "candidates": candidates,
    }


def calmest_options(options: list[dict], limit: int, skip: dict | None = None) -> list[dict]:
    """Least crowded first (long waits count against an option), one per bus number, and at most two trains per mode so the list stays varied."""
    def label(o: dict) -> str:
        return o["route_code"] if o["combo_mode"] or o["transport_mode"] == "bus" else f"{o['transport_mode']}"

    counts: dict[str, int] = defaultdict(int)
    if skip:
        counts[label(skip)] = 1
    chosen = []
    for o in sorted(options, key=lambda o: (
        o.get("disruption_count", 0) > 0,
        o["estimated_occupancy_pct"] + cfg.WAIT_PENALTY_PCT_PER_MIN * o["expected_wait_min"],
    )):
        if skip and (o["route_code"], o["suggested_departure"]) == (skip["route_code"], skip["suggested_departure"]):
            continue
        allowed = 1 if o["combo_mode"] or o["transport_mode"] == "bus" else 2
        if counts[label(o)] < allowed:
            counts[label(o)] += 1
            chosen.append({**o, "option_type": "alternative"})
        if len(chosen) == limit:
            break
    return chosen
