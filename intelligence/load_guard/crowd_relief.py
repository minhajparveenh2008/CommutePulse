"""Crowd relief: what to do when the service people would normally take is forecast crowded.

Names exact alternatives (bus number, departure time) that are clearly calmer AND stay under the
Load Guard cap, so redirected riders do not simply move the crowd somewhere else (Braess's paradox).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from intelligence.config import settings as cfg
from intelligence.load_guard.router import (
    IST, _weights, calmest_options, find_candidates, hhmm, is_crowded, trip_conditions,
)


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:5])


def usual_service(candidates: list[dict]) -> dict:
    """What most riders take: the direct service that arrives first (or the first connection if none is direct)."""
    direct = [c for c in candidates if c["transfer_count"] == 0]
    return min(direct or candidates, key=lambda c: (c["estimated_arrival"], c["suggested_departure"]))


def _calmer(options: list[dict], crowded: dict) -> list[dict]:
    """Services that are not crowded. If there are none, the ones clearly calmer than the usual service."""
    fits = [o for o in options if o["load_guard_passed"]]
    limit = crowded["estimated_occupancy_pct"] - cfg.RELIEF_MIN_DROP_PCT
    return [o for o in fits if not is_crowded(o)] or [o for o in fits if o["estimated_occupancy_pct"] <= limit]


def _with_change(option: dict, crowded: dict) -> dict:
    change = round(option["estimated_occupancy_pct"] - crowded["estimated_occupancy_pct"], 1)
    return {"occupancy_change_pct": change, "option": {**option, "option_type": "alternative"}}


def _better_times(db: Session, crowded: dict, base: int, search: dict, travel_date: str | None, now: datetime) -> list[dict]:
    """Closest calmer departure before and after the requested time, with the exact service to take."""
    day = datetime.strptime(travel_date, "%Y-%m-%d").replace(tzinfo=IST) if travel_date else now
    day = day.replace(hour=0, minute=0, second=0, microsecond=0)
    cond = trip_conditions(db, day, search["scenario"], now)
    earliest = now.hour * 60 + now.minute if day.date() == now.date() else 0
    found = []
    for direction in (-1, 1):
        for offset in cfg.RELIEF_TIME_OFFSETS_MIN:
            slot = base + direction * offset
            if slot < max(earliest, cfg.RELIEF_FIRST_HOUR * 60) or slot >= (cfg.RELIEF_LAST_HOUR + 1) * 60:
                break
            options = find_candidates(
                db, search["origin"], search["destination"], search["transport_mode"], slot, cond,
                _weights(search["preference"], search.get("weights")), search["load_guard_threshold_pct"],
                search["redirected_batch_passengers"], window=30,
            )
            # Only services that really leave near this slot count as "at this time".
            calm = [
                o for o in options
                if o["load_guard_passed"] and not is_crowded(o) and _minutes(o["suggested_departure"]) <= slot + 30
            ]
            if direction < 0:
                calm = [o for o in calm if _minutes(o["suggested_departure"]) < base]
            if calm:
                best = min(calm, key=lambda o: o["objective_score_j"])
                found.append({
                    "departure_time": hhmm(slot),
                    "shift_minutes": _minutes(best["suggested_departure"]) - base,
                    **_with_change(best, crowded),
                })
                break
    return found


def build_crowd_relief(
    db: Session, result: dict, search: dict, travel_date: str | None = None, now: datetime | None = None
) -> dict | None:
    """Calmer services now and calmer times, or None when the usual service is not crowded."""
    candidates = result.get("candidates") or []
    if not candidates:
        return None
    crowded = usual_service(candidates)
    if not is_crowded(crowded):
        return None

    now = now or datetime.now(IST)
    base = _minutes(crowded["suggested_departure"] if search.get("arrival_by") else result.get("searched_from") or search["departure_time"])
    calmer = _calmer(candidates, crowded)
    if not calmer and search["transport_mode"] != "all":   # the chosen mode is full: look at the others too
        from intelligence.load_guard.router import compute_smart_recommendations

        everything = compute_smart_recommendations(db=db, **{**search, "transport_mode": "all"}, travel_date=travel_date, now=now)
        calmer = _calmer(everything["candidates"], crowded)
    options = [_with_change(o, crowded) for o in calmest_options(calmer, cfg.RELIEF_MAX_OPTIONS)]
    times = _better_times(db, crowded, base, search, travel_date, now)
    advised = {(o["option"]["route_code"], o["option"]["suggested_departure"]) for o in options}
    avoid = [
        c for c in candidates
        if is_crowded(c) and c["transfer_count"] == 0 and (c["route_code"], c["suggested_departure"]) not in advised
    ]
    avoid.sort(key=lambda c: c["suggested_departure"])
    return {
        "requested_time": hhmm(base),
        "crowded_service": crowded,
        "calmer_options": options,
        "better_times": times,
        "avoid": [
            {k: c[k] for k in ("transport_mode", "route_code", "suggested_departure", "estimated_occupancy_pct")} for c in avoid[:6]
        ],
        "message": (
            "Take one of these less crowded services instead." if options and not is_crowded(options[0]["option"])
            else "Everything is above 50% full around this time. These are the calmest choices." if options
            else "No service at this time is clearly calmer. Travel at a different time." if times
            else "This trip is forecast to be crowded, and no nearby service or time is clearly calmer."
        ),
    }
