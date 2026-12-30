from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import secrets
import time
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import (
    AlertRecord,
    CommuterProfile,
    CrowdPrediction,
    DataSourceStatus,
    EmailAlertPlan,
    EventObservation,
    AuthSession,
    EtmTicketEvent,
    EtmTripState,
    ModelMetric,
    ModelVersion,
    NotificationPreference,
    WhatsAppVerification,
    WhatsAppDelivery,
    PassengerFeedback,
    RidershipObservation,
    Route,
    RouteShape,
    SavedJourneyRecord,
    Stop,
    StopTime,
    TrafficObservation,
    TrainingRun,
    Trip,
    TripUpdateRecord,
    Vehicle,
    VehicleObservation,
    WeatherObservation,
)
from app.notifications.whatsapp import WhatsAppNotifier
from app.schemas.api_schemas import (
    AlertPreferencesUpdate,
    LoginRequest,
    ProfileUpdateRequest,
    RecommendationRequest,
    ReviewCreate,
    SavedJourneyCreate,
    ScenarioUpdateRequest,
    SignInRequest,
    WhatsAppJourneyNotifyRequest,
    WhatsAppStartVerificationRequest,
    WhatsAppVerifyRequest,
    WhatsAppPreferenceRequest,
    EtmTicketRequest,
    EtmBusActionRequest,
    EtmTripStartRequest,
    ConductorGrantRequest,
)
from app.services.map_service import buses_on_map
from app.api.json_cache import cached_json
from app.services.account_service import (
    email_hash,
    find_account,
    forget_wrong_passwords,
    hash_password,
    login_paused,
    masked_email,
    note_wrong_password,
    password_matches,
    phone_hash,
    reconnect_old_account,
)
from app.services.simulation_service import simulation_state
from app.services.transit_service import build_coach_xray_real, build_live_heatmap
from data_pipeline.collectors.live_collector import collect_mtc_live, collect_weather_and_traffic
from data_pipeline.validators.geo_time import IST
from intelligence.load_guard.crowd_relief import build_crowd_relief
from intelligence.load_guard.router import (
    compute_smart_recommendations,
    find_direct_corridor_matches,
    resolve_stops_by_name,
)
from intelligence.physics.accumulation import propagate_queue_and_occupancy
from intelligence.predictions.crowd_pressure import estimate_crowd_pressure
from intelligence.training.train_models import TRAINING_REPORT_PATH, run_full_training
from pathlib import Path
from app.schemas.api_schemas import WhatsAppSubscribeRequest
from app.services.transit_service import build_forecast_grid
from intelligence.balance.engine import run_balancing_engine
from intelligence.config import settings as cp_settings
from intelligence.sim.compare import (
    run_adoption_and_damping_analysis,
    run_monte_carlo_comparison,
    run_section21_worked_scenario,
)
from app.schemas.api_schemas import WhatsAppConfigSaveRequest, WhatsAppTestRequest
from data_pipeline.collectors.reclaim_extras import get_chennai_live_weather, get_reclaim_bus_intelligence
from intelligence.balance.disruption import event_fading_arrivals, metering_plan
from intelligence.balance.nearby import filter_nearby_alternatives
from intelligence.predict.crowd_load_adapter import get_crowd_model_health
from intelligence.predict.crowd_model_service import get_cached_crowd_predictions, refresh_crowd_model_cache

logger = logging.getLogger("commutepulse.api")
router = APIRouter(prefix="/api")

_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)
INVALID_SUBURBAN_STOP_NAMES = {"koyambedu", "sholinganallur", "alandur"}


def _create_auth_session(db: Session, user_uid: str) -> str:
    token = f"cp-{secrets.token_urlsafe(32)}"
    db.add(AuthSession(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        user_uid=user_uid,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    ))
    db.commit()
    return token


def require_conductor(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CommuterProfile:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if session is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    profile = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == session.user_uid))
    if profile is None or profile.role != "conductor":
        raise HTTPException(status_code=403, detail="Conductor authorization required")
    return profile


def _check_conductor_bus(profile: CommuterProfile, bus_id: str) -> None:
    try:
        assigned = json.loads(profile.conductor_bus_ids_json or "[]")
    except Exception:
        assigned = []
    if assigned and bus_id not in assigned:
        raise HTTPException(status_code=403, detail="Bus is not assigned to this conductor")


def _check_rate_limit(request: Request, bucket: str, max_calls: int = 25, window_sec: int = 60) -> None:
    ip = request.client.host if request.client else "local"
    key = f"{bucket}:{ip}"
    now = time.time()
    recent = [t for t in _RATE_BUCKETS[key] if now - t < window_sec]
    if len(recent) >= max_calls:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait briefly.")
    recent.append(now)
    _RATE_BUCKETS[key] = recent


def _freshness_envelope(ts: datetime | None, status_hint: str) -> dict:
    settings = get_settings()
    now = datetime.now(IST)
    if ts is None:
        return {"last_updated": None, "freshness_status": status_hint, "age_seconds": None}
    ts_aware = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts
    age = max(0, int((now - ts_aware.astimezone(IST)).total_seconds()))
    fresh = "STALE" if (status_hint == "LIVE" and age > settings.stale_after_seconds * 4) else status_hint
    return {
        "last_updated": ts_aware.astimezone(IST).isoformat(),
        "freshness_status": fresh,
        "age_seconds": age,
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    routes_cnt = db.scalar(select(func.count(Route.id))) or 0
    stops_cnt = db.scalar(select(func.count(Stop.id))) or 0
    live_veh_cnt = db.scalar(select(func.count(func.distinct(VehicleObservation.vehicle_uid)))) or 0
    latest_w = db.scalar(select(WeatherObservation).order_by(WeatherObservation.id.desc()))
    now_ist = datetime.now(IST).isoformat()
    return {
        "status": "ok",
        "timestamp": now_ist,
        "last_updated": latest_w.retrieved_at.isoformat() if latest_w else now_ist,
        "freshness_status": latest_w.freshness_status if latest_w else "CACHED",
        "source": "CommutePulse SQLite + Real Chennai GTFS/RT",
        "data_type": "live_and_historical",
        "counts": {"routes": routes_cnt, "stops": stops_cnt, "tracked_mtc_buses": live_veh_cnt,
                   "buses_on_map": buses_on_map(db)},
        "scenario": simulation_state.to_dict(),
    }


@router.get("/data-sources")
@router.get("/data-sources/status")
def data_sources_status(db: Session = Depends(get_db)):
    rows = db.scalars(select(DataSourceStatus).order_by(DataSourceStatus.id)).all()
    now_ist = datetime.now(IST).isoformat()
    return {
        "timestamp": now_ist,
        "last_updated": now_ist,
        "freshness_status": "LIVE",
        "source": "CommutePulse Data Provenance Registry",
        "data_type": "metadata",
        "sources": [
            {
                "source_name": r.source_name,
                "transport_mode": r.transport_mode,
                "data_type": r.data_type,
                "endpoint_or_download_url": r.endpoint_url,
                "fields_available": r.fields_available,
                "date_range": r.date_range,
                "refresh_interval": r.refresh_interval,
                "authentication_required": r.authentication_required,
                "license_or_attribution": r.license_or_attribution,
                "status": r.status,
                "last_successful_fetch": r.last_successful_fetch.isoformat() if r.last_successful_fetch else None,
                "record_count": r.record_count,
                "data_quality": r.data_quality,
                "limitations": r.limitations,
                "last_error": r.last_error,
            }
            for r in rows
        ],
    }


@router.post("/data-sources/refresh")
def refresh_live_sources(db: Session = Depends(get_db)):
    mtc_res = collect_mtc_live(db, prefer_live=True)
    wt_res = collect_weather_and_traffic(db, prefer_live=True)
    cm_res = refresh_crowd_model_cache(db, scenario=simulation_state.scenario)
    return {
        "refreshed_at": datetime.now(IST).isoformat(),
        "mtc_live": mtc_res,
        "weather_traffic": wt_res,
        "crowd_model_refreshed_predictions": cm_res["total_predictions"],
    }


@router.get("/routes")
def list_routes(
    mode: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_db),
):
    stmt = select(Route)
    if mode and mode != "all":
        stmt = stmt.where(Route.transport_mode == mode)
    if q:
        stmt = stmt.where((Route.short_name.ilike(f"%{q}%")) | (Route.long_name.ilike(f"%{q}%")))
    rows = db.scalars(stmt.order_by(Route.transport_mode, Route.short_name).limit(limit)).all()
    now_ist = datetime.now(IST).isoformat()
    return {
        "timestamp": now_ist,
        "last_updated": rows[0].retrieved_at.isoformat() if rows else now_ist,
        "freshness_status": "HISTORICAL",
        "source": "ChennaiGTFS Static Feeds (MTC / CMRL / Southern Railway)",
        "data_type": "actual_schedule",
        "routes": [
            {
                "route_uid": r.route_uid,
                "gtfs_route_id": r.gtfs_route_id,
                "short_name": r.short_name,
                "long_name": r.long_name,
                "transport_mode": r.transport_mode,
                "assumed_capacity": r.assumed_capacity,
                "capacity_basis": r.capacity_basis,
                "color_hex": r.color_hex,
                "source": r.source,
            }
            for r in rows
        ],
    }


@router.get("/stops")
def list_stops(
    route_uid: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    stmt = select(Stop)
    if mode and mode != "all":
        stmt = stmt.where(Stop.transport_mode == mode)
    if q:
        stmt = stmt.where(Stop.name.ilike(f"%{q}%"))
    if route_uid:
        tr = db.scalar(select(Trip).where(Trip.route_uid == route_uid).limit(1))
        if tr:
            st_uids = db.scalars(select(StopTime.stop_uid).where(StopTime.trip_uid == tr.trip_uid)).all()
            if st_uids:
                stmt = stmt.where(Stop.stop_uid.in_(st_uids))
    rows = db.scalars(stmt.order_by(Stop.name).limit(limit)).all()
    if mode == "suburban_train":
        rows = [stop for stop in rows if stop.name.strip().lower() not in INVALID_SUBURBAN_STOP_NAMES]
    now_ist = datetime.now(IST).isoformat()
    return {
        "timestamp": now_ist,
        "last_updated": rows[0].retrieved_at.isoformat() if rows else now_ist,
        "freshness_status": "HISTORICAL",
        "source": "ChennaiGTFS Static Stops",
        "data_type": "actual_schedule",
        "stops": [
            {
                "stop_uid": s.stop_uid,
                "gtfs_stop_id": s.gtfs_stop_id,
                "name": s.name,
                "transport_mode": s.transport_mode,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "source": s.source,
            }
            for s in rows
        ],
    }


_NETWORK_GEOM_CACHE: dict[str, dict] = {}


def _mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 4:
        return "••••"
    return f"••••••{digits[-4:]}"


def _serialize_profile(p: CommuterProfile) -> dict:
    try:
        modes = json.loads(p.preferred_modes_json or '["bus","metro","suburban_train"]')
    except Exception:
        modes = ["bus", "metro", "suburban_train"]
    return {
        "user_uid": p.user_uid,
        "full_name": p.full_name,
        "phone_masked": p.phone_masked,
        "email_masked": p.email_masked,
        "auth_mode": p.auth_mode,
        "role": p.role if p.role in ("passenger", "conductor") else "passenger",
        "conductor_bus_ids": json.loads(p.conductor_bus_ids_json or "[]"),
        "preferred_language": p.preferred_language,
        "home_area": p.home_area,
        "work_area": p.work_area,
        "preferred_modes": modes,
        "morning_time": p.morning_time,
        "evening_time": p.evening_time,
        "whatsapp_opt_in": p.whatsapp_opt_in,
        "accessibility_pref": p.accessibility_pref,
        "privacy_consent": p.privacy_consent,
        "updated_at": p.updated_at.isoformat(),
    }


@router.get("/network/mode/{mode}")
def network_geometry_by_mode(mode: str, db: Session = Depends(get_db)):
    """
    Returns cached, mode-specific Chennai route shapes and clean main stations/stops
    so Crowd Map does not refetch or draw overlapping clutter across modes.
    """
    norm_mode = "suburban_train" if mode == "suburban" else mode
    if norm_mode not in ("bus", "metro", "suburban_train"):
        raise HTTPException(status_code=422, detail="mode must be bus, metro, or suburban_train")

    if norm_mode in _NETWORK_GEOM_CACHE:
        return _NETWORK_GEOM_CACHE[norm_mode]

    all_stops = db.scalars(
        select(Stop).where(Stop.transport_mode == norm_mode).order_by(Stop.name)
    ).all()
    if norm_mode == "suburban_train":
        all_stops = [stop for stop in all_stops if stop.name.strip().lower() not in INVALID_SUBURBAN_STOP_NAMES]
    clean_stops = []
    seen_stop_names = set()
    for s in all_stops:
        low = s.name.lower()
        if "entrance" in low:
            continue
        if norm_mode in ("metro", "suburban_train"):
            if low in seen_stop_names:
                continue
            seen_stop_names.add(low)
        is_interchange = any(
            k in low for k in ("central", "alandur", "guindy", "tambaram", "st. thomas", "airport", "beach")
        )
        clean_stops.append(
            {
                "stop_uid": s.stop_uid,
                "gtfs_stop_id": s.gtfs_stop_id,
                "name": s.name,
                "transport_mode": s.transport_mode,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "is_interchange": is_interchange,
                "source": s.source,
            }
        )
        if norm_mode == "bus" and len(clean_stops) >= 750:
            break

    routes_list = db.scalars(select(Route).where(Route.transport_mode == norm_mode)).all()
    shapes_out = []
    seen_corridors = set()
    # Select representative corridor shapes without 753 duplicate overlapping polylines
    for rt in routes_list:
        corridor_key = rt.short_name if norm_mode in ("metro", "bus") else rt.long_name
        if corridor_key in seen_corridors:
            continue
        pts = db.scalars(
            select(RouteShape)
            .where(RouteShape.route_uid == rt.route_uid)
            .order_by(RouteShape.shape_uid, RouteShape.pt_sequence)
            .limit(120)
        ).all()
        if len(pts) < 2:
            continue
        seen_corridors.add(corridor_key)
        color = rt.color_hex
        if norm_mode == "metro":
            color = "#2563EB" if "blue" in rt.short_name.lower() else "#22C55E"
        elif norm_mode == "suburban_train":
            color = "#FACC15"
        shapes_out.append(
            {
                "route_uid": rt.route_uid,
                "route_short_name": rt.short_name,
                "route_long_name": rt.long_name,
                "transport_mode": rt.transport_mode,
                "color_hex": color,
                "coordinates": [[p.latitude, p.longitude] for p in pts],
            }
        )
        if norm_mode == "bus" and len(shapes_out) >= 45:
            break
        if norm_mode == "suburban_train" and len(shapes_out) >= 35:
            break

    notes = {
        "bus": f"Displays {len(shapes_out)} representative MTC corridors, {len(clean_stops)} stops ({len(routes_list)} total MTC GTFS routes), and all active live GPS buses.",
        "metro": "CMRL Blue & Green Line corridors from GTFS. Phase II Orange Line geometry & real-time train GPS are unavailable in current feeds.",
        "suburban_train": "Southern Railway & MRTS corridors (Beach–Tambaram–Chengalpattu, Central–Arakkonam, Velachery MRTS). Scheduled GTFS only; no live train GPS feed.",
    }
    payload = {
        "transport_mode": norm_mode,
        "total_routes_in_gtfs": len(routes_list),
        "total_stops_in_gtfs": len(all_stops),
        "gps_tracking_available": norm_mode == "bus",
        "coverage_note": notes[norm_mode],
        "shapes": shapes_out,
        "stops": clean_stops,
    }
    _NETWORK_GEOM_CACHE[norm_mode] = payload
    return payload


@router.get("/vehicles/live")
def live_vehicles(
    route: str | None = Query(default=None),
    limit: int = Query(default=2500, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    latest_ts = db.scalar(select(func.max(VehicleObservation.source_timestamp)))
    if latest_ts is None:
        return {
            "timestamp": datetime.now(IST).isoformat(),
            "last_updated": None,
            "freshness_status": "UNAVAILABLE",
            "source": "maps.reclaim.city/mapsv2/rt/vehicle_positions.json",
            "data_type": "actual",
            "total_returned": 0,
            "total_gtfs_mtc_routes": db.scalar(select(func.count(Route.id)).where(Route.transport_mode == "bus")) or 0,
            "vehicles": [],
        }

    cutoff = latest_ts - timedelta(minutes=10)
    q = select(VehicleObservation).where(VehicleObservation.source_timestamp >= cutoff)
    if route:
        q = q.where(VehicleObservation.route_uid.ilike(f"%{route}%"))
    rows = db.scalars(q.order_by(VehicleObservation.source_timestamp.desc()).limit(limit * 2)).all()

    route_map = {
        r.route_uid: r
        for r in db.scalars(select(Route).where(Route.transport_mode == "bus")).all()
    }
    # Index latest trip_updates per vehicle_uid cleanly
    tu_rows = db.execute(
        select(TripUpdateRecord.vehicle_uid, Stop.name)
        .join(Stop, Stop.stop_uid == TripUpdateRecord.stop_uid)
        .where(TripUpdateRecord.vehicle_uid.is_not(None))
        .order_by(TripUpdateRecord.id.desc())
        .limit(3000)
    ).all()
    next_stop_by_veh: dict[str, list[str]] = defaultdict(list)
    for v_uid, s_name in tu_rows:
        if v_uid and len(next_stop_by_veh[v_uid]) < 3 and s_name not in next_stop_by_veh[v_uid]:
            next_stop_by_veh[v_uid].append(s_name)

    crowd_by_line: dict[str, float] = {}
    try:
        cm = get_cached_crowd_predictions(db, scenario=simulation_state.scenario, horizon_hours=0)
        for ln in ("500P", "E18"):
            vals = [p["predicted_load_pct"] for p in cm["predictions"] if p["mode"] == "bus" and p["line"] == ln]
            if vals:
                crowd_by_line[f"MTC:{ln}"] = round(sum(vals) / len(vals), 1)
    except Exception:
        pass

    seen = set()
    vehicles = []
    for r in rows:
        if r.vehicle_uid in seen:
            continue
        seen.add(r.vehicle_uid)
        rt_obj = route_map.get(r.route_uid or "")
        upcoming = next_stop_by_veh.get(r.vehicle_uid, [])
        est_crowd = crowd_by_line.get(r.route_uid or "")
        vehicles.append(
            {
                "vehicle_uid": r.vehicle_uid,
                "route_uid": r.route_uid,
                "route_short_name": rt_obj.short_name if rt_obj else (r.route_uid.split(":")[-1] if r.route_uid else None),
                "route_long_name": rt_obj.long_name if rt_obj else None,
                "trip_uid": r.trip_uid,
                "transport_mode": r.transport_mode,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "bearing": r.bearing,
                "speed_mps": r.speed_mps,
                "next_stop_name": upcoming[0] if upcoming else None,
                "upcoming_stops": upcoming,
                "estimated_crowd_pct": est_crowd,
                "source_timestamp": r.source_timestamp.isoformat(),
                "freshness_status": r.freshness_status,
            }
        )
        if len(vehicles) >= limit:
            break

    env = _freshness_envelope(latest_ts, rows[0].freshness_status if rows else "CACHED")
    return {
        "timestamp": datetime.now(IST).isoformat(),
        **env,
        "source": "Reclaim Chennai MTC GTFS-RT VehiclePositions (Real GPS)",
        "data_type": "actual",
        "total_returned": len(vehicles),
        "total_gtfs_mtc_routes": len(route_map),
        "fleet_coverage_note": f"Showing {len(vehicles):,} live GPS buses currently reporting (covers partial active fleet across {len(route_map):,} GTFS routes).",
        "vehicles": vehicles,
    }


@router.get("/vehicles/{vehicle_id}")
def get_vehicle_detail(vehicle_id: str, db: Session = Depends(get_db)):
    vuid = vehicle_id if ":" in vehicle_id else f"MTC:{vehicle_id}"
    veh = db.scalar(select(Vehicle).where(Vehicle.vehicle_uid == vuid))
    obs = db.scalar(
        select(VehicleObservation)
        .where(VehicleObservation.vehicle_uid == vuid)
        .order_by(VehicleObservation.source_timestamp.desc())
    )
    if veh is None and obs is None:
        raise HTTPException(status_code=404, detail=f"Vehicle '{vehicle_id}' not found")
    env = _freshness_envelope(obs.source_timestamp if obs else None, obs.freshness_status if obs else "HISTORICAL")
    return {
        "timestamp": datetime.now(IST).isoformat(),
        **env,
        "source": "Reclaim Chennai MTC Vehicles + GTFS-RT",
        "data_type": "actual",
        "vehicle_uid": vuid,
        "route_uid": (obs.route_uid if obs else None) or (veh.route_uid if veh else None),
        "service_type": veh.service_type if veh else None,
        "is_ac": veh.is_ac if veh else False,
        "is_electric": veh.is_electric if veh else False,
        "is_low_floor": veh.is_low_floor if veh else False,
        "assumed_capacity": veh.assumed_capacity if veh else 65,
        "capacity_basis": veh.capacity_basis if veh else "assumed_standard_mtc_bus",
        "latest_position": (
            {
                "latitude": obs.latitude,
                "longitude": obs.longitude,
                "bearing": obs.bearing,
                "speed_mps": obs.speed_mps,
                "source_timestamp": obs.source_timestamp.isoformat(),
            }
            if obs
            else None
        ),
    }


@router.get("/departures")
def get_departures(
    stop: str = Query(..., min_length=2),
    mode: str | None = Query(default=None),
    route_uid: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    now_ist = datetime.now(IST)
    now_hhmm = now_ist.strftime("%H:%M:%S")
    norm_mode = "suburban_train" if mode == "suburban" else mode
    matched_stops = resolve_stops_by_name(db, stop, norm_mode or "all", limit=20)
    if not matched_stops:
        return {
            "timestamp": now_ist.isoformat(),
            "last_updated": None,
            "freshness_status": "UNAVAILABLE",
            "source": "ChennaiGTFS + MTC GTFS-RT TripUpdates",
            "data_type": "actual_schedule_and_live_rt",
            "departures": [],
        }

    stop_uids = [s.stop_uid for s in matched_stops]
    stop_map = {s.stop_uid: s for s in matched_stops}

    # Combine live TripUpdates (MTC bus only) with chronologically sorted future GTFS departures
    live_tu = []
    if not norm_mode or norm_mode in ("all", "bus"):
        tu_q = select(TripUpdateRecord).where(TripUpdateRecord.stop_uid.in_(stop_uids))
        if route_uid:
            tu_q = tu_q.where(TripUpdateRecord.route_uid == route_uid)
        live_tu = db.scalars(tu_q.order_by(TripUpdateRecord.source_timestamp.desc()).limit(limit)).all()

    sched_q = (
        select(StopTime, Trip, Route)
        .join(Trip, Trip.trip_uid == StopTime.trip_uid)
        .join(Route, Route.route_uid == Trip.route_uid)
        .where(
            StopTime.stop_uid.in_(stop_uids),
            StopTime.departure_time >= now_hhmm,
            StopTime.departure_time < "24:00:00",
        )
    )
    if norm_mode and norm_mode != "all":
        sched_q = sched_q.where(Route.transport_mode == norm_mode)
    if route_uid:
        sched_q = sched_q.where(Route.route_uid == route_uid)
    sched_future = db.execute(
        sched_q.where(StopTime.departure_time >= now_hhmm)
        .order_by(StopTime.departure_time.asc())
        .limit(limit * 3)
    ).all()
    sched_after_midnight = db.execute(
        sched_q.where(StopTime.departure_time < now_hhmm)
        .order_by(StopTime.departure_time.asc())
        .limit(limit)
    ).all()
    sched_st = [*sched_future, *sched_after_midnight]

    departures = []
    seen_sched: set[tuple[str, str]] = set()
    for tu in live_tu:
        if tu.predicted_arrival_ts is not None:
            pa_aware = (
                tu.predicted_arrival_ts.replace(tzinfo=timezone.utc)
                if tu.predicted_arrival_ts.tzinfo is None
                else tu.predicted_arrival_ts
            )
            if pa_aware.astimezone(IST) < now_ist:
                continue
        st = stop_map.get(tu.stop_uid)
        departures.append(
            {
                "type": "live_trip_update",
                "freshness_status": tu.freshness_status,
                "transport_mode": "bus",
                "route_uid": tu.route_uid,
                "route_short_name": tu.route_uid.split(":")[-1],
                "trip_uid": tu.trip_uid,
                "vehicle_uid": tu.vehicle_uid,
                "stop_name": st.name if st else tu.stop_uid,
                "predicted_arrival": tu.predicted_arrival_ts.isoformat() if tu.predicted_arrival_ts else None,
                "departure_time": (
                    tu.predicted_arrival_ts.astimezone(IST).strftime("%H:%M")
                    if tu.predicted_arrival_ts and tu.predicted_arrival_ts.tzinfo
                    else None
                ),
                "is_next_day": False,
                "delay_seconds": tu.delay_seconds,
                "source": tu.source,
            }
        )

    for st_row, trip, route in sched_st:
        dep_raw = st_row.departure_time
        is_next_day = dep_raw < now_hhmm or dep_raw >= "24:"
        dep_hhmm = dep_raw[:5]
        if dep_hhmm >= "24:":
            hh_n = int(dep_hhmm[:2]) % 24
            dep_hhmm = f"{hh_n:02d}:{dep_hhmm[3:5]}"
        dedup_k = (route.short_name, dep_hhmm, is_next_day)
        if dedup_k in seen_sched:
            continue
        seen_sched.add(dedup_k)
        st = stop_map.get(st_row.stop_uid)
        departures.append(
            {
                "type": "gtfs_scheduled",
                "freshness_status": "SCHEDULED",
                "transport_mode": route.transport_mode,
                "route_uid": route.route_uid,
                "route_short_name": route.short_name,
                "trip_uid": trip.trip_uid,
                "stop_name": st.name if st else st_row.stop_uid,
                "departure_time": dep_hhmm,
                "is_next_day": is_next_day,
                "headsign": trip.headsign or route.long_name,
                "source": route.source,
            }
        )

    departures.sort(key=lambda d: (bool(d.get("is_next_day")), d.get("departure_time") or "99:99"))

    return {
        "timestamp": now_ist.isoformat(),
        "last_updated": live_tu[0].source_timestamp.isoformat() if live_tu else now_ist.isoformat(),
        "freshness_status": "LIVE" if live_tu else "HISTORICAL",
        "source": "ChennaiGTFS Schedules + Reclaim MTC TripUpdates",
        "data_type": "live_and_scheduled",
        "departures": departures[:limit],
    }


@router.get("/crowd/predict")
def crowd_predict(
    route_uid: str = Query(...),
    stop_uid: str = Query(...),
    horizon_minutes: int = Query(default=15),
    db: Session = Depends(get_db),
):
    if horizon_minutes not in (0, 15, 30, 60, 120):
        raise HTTPException(status_code=422, detail="horizon_minutes must be 0, 15, 30, 60, or 120")
    route = db.scalar(select(Route).where(Route.route_uid == route_uid))
    stop = db.scalar(select(Stop).where(Stop.stop_uid == stop_uid))
    if not route or not stop:
        raise HTTPException(status_code=404, detail="Route or stop not found")

    cp = estimate_crowd_pressure(db, route, stop, horizon_minutes=horizon_minutes, scenario=simulation_state.scenario)
    phys = propagate_queue_and_occupancy(
        crowd_pressure_index=cp["crowd_pressure_index"],
        assumed_capacity=cp["assumed_vehicle_capacity"],
        capacity_basis=cp["capacity_basis"],
        headway_min=cp["estimated_headway_min"],
        horizon_minutes=horizon_minutes,
        rain_mm=cp["factors"]["rainfall_mm"],
    )

    db.add(
        CrowdPrediction(
            route_uid=route.route_uid,
            stop_uid=stop.stop_uid,
            transport_mode=route.transport_mode,
            horizon_minutes=horizon_minutes,
            crowd_pressure_index=cp["crowd_pressure_index"],
            predicted_delay_seconds=cp["predicted_delay_seconds"],
            predicted_speed_kmph=cp["predicted_speed_kmph"],
            estimated_occupancy_pct=phys.estimated_occupancy_pct,
            crowd_level=cp["crowd_level"],
            measurement_type=cp["measurement_type"],
            confidence=cp["confidence"],
            model_version=cp["model_version"],
            source="Model B + Physics + Model C",
        )
    )
    db.commit()

    return {
        "timestamp": datetime.now(IST).isoformat(),
        **cp,
        "physics": {
            "waiting_passengers_p": phys.waiting_passengers_p,
            "onboard_passengers_v": phys.onboard_passengers_v,
            "vehicle_capacity": phys.vehicle_capacity,
            "capacity_basis": phys.capacity_basis,
            "estimated_occupancy_pct": phys.estimated_occupancy_pct,
            "explanation": phys.explanation,
        },
        "source": "CommutePulse Model B + Physics + Real Chennai Feeds",
    }


HEATMAP_KEEP_S = 120   # stop forecasts change by the hour, so two minutes old is still current


@router.get("/crowd/heatmap")
def crowd_heatmap(
    horizon_minutes: int = Query(default=15, ge=0, le=120),
    mode: str | None = Query(default=None),
    route_uids: str | None = Query(default=None, max_length=500),
    db: Session = Depends(get_db),
):
    selected_routes = [item for item in (route_uids or "").split(",") if item]
    key = ("heatmap", horizon_minutes, mode, tuple(sorted(selected_routes)), simulation_state.scenario)
    return cached_json(
        key,
        HEATMAP_KEEP_S,
        lambda: _crowd_heatmap(db, horizon_minutes, mode, selected_routes),
    )


def _crowd_heatmap(
    db: Session,
    horizon_minutes: int,
    mode: str | None,
    route_uids: list[str] | None = None,
) -> dict:
    res = build_live_heatmap(db, horizon_minutes=horizon_minutes, mode=mode)
    if route_uids:
        selected_set = set(route_uids)
        res["stops"] = [point for point in res["stops"] if point.get("route_uid") in selected_set]
        res["route_shapes"] = [
            shape for shape in res["route_shapes"]
            if shape.get("route_uid") in selected_set
        ]
        res["journey_specific"] = True
        res["selected_route_uids"] = route_uids
    hr_offset = max(0, min(2, round(horizon_minutes / 60)))
    cm = get_cached_crowd_predictions(db, scenario=simulation_state.scenario, horizon_hours=hr_offset)
    cm_mode = "suburban" if mode == "suburban_train" else mode
    cm_stops = [
        p for p in cm["predictions"]
        if (not cm_mode or cm_mode == "all" or p["mode"] == cm_mode)
    ]
    res["crowd_model_summary"] = cm["summary_by_mode"]
    res["crowd_model_stops"] = cm_stops
    res["crowd_model_meta"] = {
        "model_version": cm["model_version"],
        "provenance": cm["provenance"],
        "prediction_timestamp": cm["prediction_timestamp"],
        "any_stale": cm["any_stale"],
    }
    return res


@router.get("/crowd-model/health")
def crowd_model_health():
    settings = get_settings()
    try:
        health = get_crowd_model_health()
        health["auto_refresh_interval_seconds"] = settings.mtc_rt_refresh_seconds
        health["stale_after_seconds"] = settings.stale_after_seconds
        return health
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"crowd_model.txt unavailable: {exc}") from exc


@router.get("/crowd-model/predictions")
def crowd_model_predictions(
    mode: str = Query(default="all"),
    line: str | None = Query(default=None),
    direction: str | None = Query(default=None),
    stop: str | None = Query(default=None),
    horizon_hours: int = Query(default=0, ge=0, le=2),
    refresh: bool = Query(default=False),
    limit: int = Query(default=250, ge=1, le=600),
    db: Session = Depends(get_db),
):
    norm_mode = "suburban" if mode == "suburban_train" else mode
    if norm_mode not in ("all", "bus", "metro", "suburban"):
        raise HTTPException(status_code=422, detail="mode must be all, bus, metro, or suburban")
    try:
        snapshot = get_cached_crowd_predictions(
            db,
            scenario=simulation_state.scenario,
            horizon_hours=horizon_hours,
            force_refresh=refresh,
        )
    except Exception as exc:
        logger.error("crowd_model.txt inference failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Prediction unavailable: {exc}") from exc

    rows = snapshot["predictions"]
    if norm_mode != "all":
        rows = [r for r in rows if r["mode"] == norm_mode]
    if line:
        rows = [r for r in rows if line.lower() in r["line"].lower()]
    if direction:
        rows = [r for r in rows if direction.lower() in r["direction"].lower()]
    if stop:
        q = stop.lower()
        rows = [r for r in rows if q in r["stop_name"].lower() or q in r["stop_id"].lower()]

    rows_sorted = sorted(rows, key=lambda r: (r["mode"], r["line"], r["direction"], r["stop_seq"]))
    return {
        "prediction_timestamp": snapshot["prediction_timestamp"],
        "target_timestamp": snapshot["target_timestamp"],
        "horizon_hours": horizon_hours,
        "scenario": snapshot["scenario"],
        "model_version": snapshot["model_version"],
        "provenance": snapshot["provenance"],
        "source_data_timestamps": snapshot["source_data_timestamps"],
        "any_stale": snapshot["any_stale"],
        "cache_hit": snapshot.get("cache_hit", False),
        "cache_age_seconds": snapshot.get("cache_age_seconds", 0.0),
        "filtered_count": len(rows_sorted),
        "summary_by_mode": snapshot["summary_by_mode"],
        "unavailable_features": snapshot["unavailable_features"],
        "predictions": rows_sorted[:limit],
    }


@router.get("/crowd/timeline")
def crowd_timeline(
    route_uid: str = Query(...),
    stop_uid: str = Query(...),
    db: Session = Depends(get_db),
):
    route = db.scalar(select(Route).where(Route.route_uid == route_uid))
    stop = db.scalar(select(Stop).where(Stop.stop_uid == stop_uid))
    if not route or not stop:
        raise HTTPException(status_code=404, detail="Route or stop not found")

    points = []
    last_upd = None
    fresh = "ESTIMATED"
    for h in (0, 15, 30, 60, 120):
        cp = estimate_crowd_pressure(db, route, stop, horizon_minutes=h, scenario=simulation_state.scenario)
        phys = propagate_queue_and_occupancy(
            crowd_pressure_index=cp["crowd_pressure_index"],
            assumed_capacity=cp["assumed_vehicle_capacity"],
            capacity_basis=cp["capacity_basis"],
            headway_min=cp["estimated_headway_min"],
            horizon_minutes=h,
            rain_mm=cp["factors"]["rainfall_mm"],
        )
        last_upd = cp["last_updated"]
        fresh = cp["freshness_status"]
        points.append(
            {
                "horizon_minutes": h,
                "label": "Now" if h == 0 else f"+{h}m",
                "crowd_pressure_index": cp["crowd_pressure_index"],
                "estimated_occupancy_pct": phys.estimated_occupancy_pct,
                "waiting_passengers_p": phys.waiting_passengers_p,
                "onboard_passengers_v": phys.onboard_passengers_v,
                "crowd_level": cp["crowd_level"],
                "predicted_delay_seconds": cp["predicted_delay_seconds"],
            }
        )

    return {
        "timestamp": datetime.now(IST).isoformat(),
        "last_updated": last_upd,
        "freshness_status": fresh,
        "data_type": "simulated" if simulation_state.scenario != "normal" else "estimated",
        "source": "Model B + Physics Trajectory",
        "route_uid": route.route_uid,
        "route_short_name": route.short_name,
        "stop_uid": stop.stop_uid,
        "stop_name": stop.name,
        "points": points,
    }


@router.get("/forecast")
def forecast_5min_grid(
    stop_id: str | None = Query(default=None),
    route_uid: str | None = Query(default=None),
    mode: str = Query(default="all"),
    t_from: int = Query(default=0, ge=0, le=120),
    t_to: int = Query(default=120, ge=0, le=120),
    db: Session = Depends(get_db),
):
    route = None
    if route_uid:
        route = db.scalar(select(Route).where((Route.route_uid == route_uid) | (Route.short_name == route_uid)))
    if route is None and mode != "all":
        route = db.scalar(select(Route).where(Route.transport_mode == mode).limit(1))
    if route is None:
        route = db.scalar(select(Route).where(Route.route_uid.in_(["MTC:21G", "CMRL:Blue", "SRR:SUBURBAN"])).limit(1)) or db.scalar(select(Route).limit(1))

    stop = None
    if stop_id:
        stop = db.scalar(select(Stop).where((Stop.stop_uid == stop_id) | (Stop.name.ilike(f"%{stop_id}%"))).limit(1))
    if stop is None and route is not None:
        stop = db.scalar(select(Stop).where(Stop.transport_mode == route.transport_mode).limit(1))
    if stop is None:
        stop = db.scalar(select(Stop).limit(1))
    if not route or not stop:
        raise HTTPException(status_code=404, detail="No Chennai route or stop available for forecast.")

    grid = build_forecast_grid(db, route, stop)
    grid["points"] = [p for p in grid["points"] if t_from <= p["horizon_minutes"] <= t_to]
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "data_type": grid["source"],
        "measurement_status": "SIMULATED" if grid["source"] == "simulated" else "ESTIMATED",
        **grid,
    }


@router.get("/journey/services")
def journey_matching_services(
    origin: str = Query(..., min_length=2),
    destination: str = Query(..., min_length=2),
    mode: str = Query(default="bus"),
    route_uid: str | None = Query(default=None),
    vehicle_id: str | None = Query(default=None),
    travel_date: str | None = Query(default=None),
    horizon_minutes: int = Query(default=15, ge=0, le=120),
    db: Session = Depends(get_db),
):
    """
    Returns strictly corridor-verified services that actually serve BOTH origin and destination
    in the selected transport_mode and travel direction, chronologically sorted future departures,
    and a crowd estimate bound strictly to the selected service & origin stop.
    """
    norm_mode = "suburban_train" if mode == "suburban" else mode
    if norm_mode not in ("bus", "metro", "suburban_train"):
        raise HTTPException(status_code=422, detail="mode must be bus, metro, or suburban_train")

    now_ist = datetime.now(IST)
    today_str = now_ist.strftime("%Y-%m-%d")
    is_future_date = bool(travel_date and travel_date > today_str)
    ref_hhmm = "04:00:00" if is_future_date else now_ist.strftime("%H:%M:%S")

    # Resolve route from live vehicle click if provided
    resolved_route_uid = route_uid
    if vehicle_id and not resolved_route_uid:
        vuid = vehicle_id if ":" in vehicle_id else f"MTC:{vehicle_id}"
        v_obs = db.scalar(
            select(VehicleObservation)
            .where(VehicleObservation.vehicle_uid == vuid)
            .order_by(VehicleObservation.source_timestamp.desc())
        )
        if v_obs and v_obs.route_uid:
            resolved_route_uid = v_obs.route_uid

    matches = find_direct_corridor_matches(db, origin.strip(), destination.strip(), mode_filter=norm_mode, limit_per_mode=25)
    # Also ensure clicked vehicle's exact route appears if it serves this mode cleanly
    if resolved_route_uid and not any(m["route"].route_uid == resolved_route_uid for m in matches):
        rt_exact = db.scalar(select(Route).where(Route.route_uid == resolved_route_uid, Route.transport_mode == norm_mode))
        if rt_exact:
            o_s = resolve_stops_by_name(db, origin.strip(), norm_mode, limit=1)
            d_s = resolve_stops_by_name(db, destination.strip(), norm_mode, limit=1)
            if not o_s:
                tr_f = db.scalar(select(Trip).where(Trip.route_uid == rt_exact.route_uid).limit(1))
                st_f = db.scalar(select(StopTime).where(StopTime.trip_uid == tr_f.trip_uid).order_by(StopTime.stop_sequence).limit(1)) if tr_f else None
                if st_f:
                    o_s = [db.scalar(select(Stop).where(Stop.stop_uid == st_f.stop_uid))]
            if o_s and o_s[0]:
                tr_f = db.scalar(select(Trip).where(Trip.route_uid == rt_exact.route_uid).limit(1))
                if tr_f:
                    matches.insert(
                        0,
                        {
                            "route": rt_exact,
                            "trip": tr_f,
                            "origin_stop": o_s[0],
                            "dest_stop": d_s[0] if d_s else o_s[0],
                            "stop_hops": 6,
                            "transfers": 0,
                        },
                    )

    if not matches:
        no_svc_msg = (
            "No direct metro service connects these locations. Try a bus or suburban alternative."
            if norm_mode == "metro"
            else f"No direct {norm_mode.replace('_', ' ')} service connects {origin.strip()} and {destination.strip()}."
        )
        return {
            "timestamp": now_ist.isoformat(),
            "origin": origin.strip(),
            "destination": destination.strip(),
            "transport_mode": norm_mode,
            "available": False,
            "message": "No matching service currently available.",
            "helpful_message": no_svc_msg,
            "services": [],
            "selected_service": None,
            "upcoming_departures": [],
            "crowd_prediction": None,
        }

    st1 = aliased(StopTime)
    st2 = aliased(StopTime)
    matched_route_uids = [m["route"].route_uid for m in matches]
    o_stop_uids = list({m["origin_stop"].stop_uid for m in matches})
    d_stop_uids = list({m["dest_stop"].stop_uid for m in matches})

    dep_rows = db.execute(
        select(Route.route_uid, Route.short_name, Route.long_name, st1.departure_time, st2.arrival_time, Trip.headsign)
        .join(Trip, Trip.route_uid == Route.route_uid)
        .join(st1, st1.trip_uid == Trip.trip_uid)
        .join(st2, st2.trip_uid == Trip.trip_uid)
        .where(
            Route.route_uid.in_(matched_route_uids),
            st1.stop_uid.in_(o_stop_uids),
            st2.stop_uid.in_(d_stop_uids),
            st1.stop_sequence < st2.stop_sequence,
            st1.departure_time >= ref_hhmm,
        )
        .order_by(st1.departure_time.asc())
        .limit(100)
    ).all()

    earliest_by_route: dict[str, tuple[str, str]] = {}
    all_future_deps = []
    seen_dep = set()
    for r_uid, r_short, r_long, dep_t, arr_t, headsign in dep_rows:
        dep_hhmm = dep_t[:5]
        arr_hhmm = arr_t[:5] if arr_t else ""
        if dep_hhmm >= "24:":
            dep_hhmm = f"{int(dep_hhmm[:2]) % 24:02d}:{dep_hhmm[3:5]}"
        if arr_hhmm >= "24:":
            arr_hhmm = f"{int(arr_hhmm[:2]) % 24:02d}:{arr_hhmm[3:5]}"
        if r_uid not in earliest_by_route:
            earliest_by_route[r_uid] = (dep_hhmm, arr_hhmm)
        k = (r_uid, dep_hhmm)
        if k not in seen_dep:
            seen_dep.add(k)
            all_future_deps.append(
                {
                    "route_uid": r_uid,
                    "route_short_name": r_short,
                    "headsign": headsign or r_long,
                    "departure_time": dep_hhmm,
                    "arrival_time": arr_hhmm,
                    "transport_mode": norm_mode,
                    "freshness_status": "SCHEDULED",
                    "source": "ChennaiGTFS Schedule",
                }
            )

    services = []
    for m in matches:
        rt: Route = m["route"]
        o_st: Stop = m["origin_stop"]
        d_st: Stop = m["dest_stop"]
        hops = m["stop_hops"]
        spd = 20.0 if norm_mode == "bus" else 34.0
        est_dur = max(6, round(hops * (3.0 if norm_mode == "bus" else 2.4) * (20.0 / spd)))
        dep_pair = earliest_by_route.get(rt.route_uid)
        services.append(
            {
                "route_uid": rt.route_uid,
                "route_short_name": rt.short_name,
                "route_long_name": rt.long_name,
                "transport_mode": rt.transport_mode,
                "origin_stop_uid": o_st.stop_uid,
                "origin_stop_name": o_st.name,
                "destination_stop_uid": d_st.stop_uid,
                "destination_stop_name": d_st.name,
                "direction": m["trip"].headsign or f"{o_st.name} -> {d_st.name}",
                "stop_hops": hops,
                "estimated_duration_min": est_dur,
                "next_departure": dep_pair[0] if dep_pair else None,
                "estimated_arrival": dep_pair[1] if dep_pair and dep_pair[1] else None,
            }
        )

    selected_svc = next((s for s in services if resolved_route_uid and s["route_uid"] == resolved_route_uid), services[0])
    selected_match = next(m for m in matches if m["route"].route_uid == selected_svc["route_uid"])

    selected_deps = [d for d in all_future_deps if d["route_uid"] == selected_svc["route_uid"]]
    upcoming_departures = (selected_deps if selected_deps else all_future_deps)[:12]

    # Bind crowd prediction strictly to the selected service and its verified origin stop
    crowd_prediction = None
    try:
        lgbm_mode = "suburban" if norm_mode == "suburban_train" else norm_mode
        snap = get_cached_crowd_predictions(db, scenario=simulation_state.scenario, horizon_hours=round(horizon_minutes / 60))
        s_short = selected_svc["route_short_name"].lower()
        s_long = selected_svc["route_long_name"].lower()
        o_name = selected_svc["origin_stop_name"].lower()
        o_q = origin.strip().lower()
        lgbm_match = next(
            (
                p
                for p in snap["predictions"]
                if p["mode"] == lgbm_mode
                and (
                    s_short in p["line"].lower()
                    or p["line"].lower() in s_short
                    or p["line"].lower() in s_long
                    or (lgbm_mode == "metro" and s_short in p["line"].lower())
                )
                and (o_name in p["stop_name"].lower() or p["stop_name"].lower() in o_name or o_q in p["stop_name"].lower())
            ),
            None,
        )
        if lgbm_match:
            crowd_prediction = {
                "predicted_load_pct": lgbm_match["predicted_load_pct"],
                "crowd_level": lgbm_match["crowd_level"],
                "associated_stop": lgbm_match["stop_name"],
                "associated_service": f"{selected_svc['route_short_name']} ({lgbm_match['line']})",
                "prediction_timestamp": lgbm_match["prediction_timestamp"],
                "horizon_minutes": horizon_minutes,
                "data_freshness": lgbm_match["data_freshness"],
                "confidence": "Deterministic point estimate (crowd_model.txt)",
                "provenance": lgbm_match["provenance"],
            }
    except Exception:
        crowd_prediction = None

    if crowd_prediction is None:
        cp = estimate_crowd_pressure(
            db,
            selected_match["route"],
            selected_match["origin_stop"],
            horizon_minutes=horizon_minutes,
            scenario=simulation_state.scenario,
        )
        phys = propagate_queue_and_occupancy(
            crowd_pressure_index=cp["crowd_pressure_index"],
            assumed_capacity=cp["assumed_vehicle_capacity"],
            capacity_basis=cp["capacity_basis"],
            headway_min=cp["estimated_headway_min"],
            horizon_minutes=horizon_minutes,
            rain_mm=cp["factors"]["rainfall_mm"],
        )
        lvl = "Low" if phys.estimated_occupancy_pct < 50 else "Medium" if phys.estimated_occupancy_pct < 80 else "High"
        crowd_prediction = {
            "predicted_load_pct": round(phys.estimated_occupancy_pct, 1),
            "crowd_level": lvl,
            "associated_stop": selected_svc["origin_stop_name"],
            "associated_service": f"{selected_svc['route_short_name']} — {selected_svc['route_long_name']}",
            "prediction_timestamp": cp["last_updated"],
            "horizon_minutes": horizon_minutes,
            "data_freshness": cp["freshness_status"],
            "confidence": f"{round(cp['confidence'] * 100)}% ({cp['model_version']})",
            "provenance": "service_corridor_estimate",
        }

    return {
        "timestamp": now_ist.isoformat(),
        "origin": origin.strip(),
        "destination": destination.strip(),
        "transport_mode": norm_mode,
        "available": True,
        "message": f"{len(services)} matching {norm_mode.replace('_', ' ')} service(s) found.",
        "services": services,
        "selected_service": selected_svc,
        "upcoming_departures": upcoming_departures,
        "crowd_prediction": crowd_prediction,
    }


@router.get("/coach/{vehicle_id}")
@router.get("/vehicle/{vehicle_id}/coaches")
def coach_xray(
    vehicle_id: str,
    horizon_minutes: int = Query(default=15, ge=0, le=120),
    origin_stop: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    res = build_coach_xray_real(
        db,
        vehicle_or_route_id=vehicle_id,
        horizon_minutes=horizon_minutes,
        origin_stop=origin_stop,
    )
    if res is None:
        raise HTTPException(status_code=404, detail=f"Vehicle or route '{vehicle_id}' not found")
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "freshness_status": res["measurement_status"],
        "data_type": res["measurement_status"].lower(),
        **res,
    }


@router.post("/recommendations")
@router.post("/guidance")
def post_recommendations(payload: RecommendationRequest, db: Session = Depends(get_db)):
    if payload.origin.strip().lower() == payload.destination.strip().lower():
        raise HTTPException(status_code=422, detail="Origin and destination must be different.")
    effective_weights = payload.weights.model_dump() if payload.weights else {
        "w1_time": 0.35, "w2_crowd": 0.40, "w3_reliability": 0.15, "w4_transfer": 0.10
    }
    if payload.need_space:
        effective_weights["w2_crowd"] = round(min(0.85, effective_weights["w2_crowd"] * 2.0), 3)

    search = dict(
        origin=payload.origin.strip(),
        destination=payload.destination.strip(),
        transport_mode=payload.transport_mode,
        preference=payload.preference,
        departure_time=payload.departure_time,
        horizon_minutes=payload.horizon_minutes,
        load_guard_threshold_pct=payload.load_guard_threshold_pct or simulation_state.load_guard_max_occupancy_pct,
        redirected_batch_passengers=payload.redirected_passengers,
        weights=effective_weights,
        scenario=simulation_state.scenario,
        arrival_by=payload.arrival_by,
    )
    res = compute_smart_recommendations(db=db, **search, travel_date=payload.travel_date)
    crowd_relief = build_crowd_relief(db, res, search, travel_date=payload.travel_date)
    res.pop("candidates", None)

    now_ist = datetime.now(IST)
    if not res.get("route_available", True) or res.get("primary_decision") is None:
        return {
            "timestamp": now_ist.isoformat(),
            "last_updated": now_ist.isoformat(),
            "freshness_status": "UNAVAILABLE",
            "data_type": "unavailable",
            "source": "ChennaiGTFS",
            **res,
            "crowd_relief": None,
            "balancing": None,
        }

    # Pull recent commuter accuracy reviews for scalar Kalman occupancy update
    recent_revs = db.scalars(
        select(PassengerFeedback)
        .where(PassengerFeedback.accuracy_feedback.is_not(None))
        .order_by(PassengerFeedback.created_at.desc())
        .limit(10)
    ).all()
    review_signals = [(r.accuracy_feedback, 0.7) for r in recent_revs if r.accuracy_feedback]

    all_opts_raw = [x for x in [res["primary_decision"], *res["alternatives"]] if x]
    engine_options = []
    for idx, opt in enumerate(all_opts_raw):
        cap = 1500 if opt["transport_mode"] == "suburban_train" else 900 if opt["transport_mode"] == "metro" else 70
        p90_load = min(cap, (opt["estimated_occupancy_pct"] / 100.0) * cap * 1.08)
        engine_options.append(
            {
                "option_id": opt["route_uid"],
                "label": f"{opt['route_code']} ({opt['transport_mode']})",
                "travel_time": opt["estimated_travel_min"],
                "extra_wait": opt["expected_wait_min"],
                "capacity": cap,
                "p90_load": p90_load,
                "platform_area_m2": 450.0 if opt["transport_mode"] != "bus" else 120.0,
                "platform_waiting": 45.0,
            }
        )

    now_ist = datetime.now(IST)
    hh, mm = [int(x) for x in payload.departure_time.split(":")]
    dep_ts = now_ist.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if dep_ts < now_ist - timedelta(hours=6):
        dep_ts += timedelta(days=1)

    group_id = f"{payload.origin.strip().lower()}->{payload.destination.strip().lower()}"
    theta = (payload.load_guard_threshold_pct or simulation_state.load_guard_max_occupancy_pct) / 100.0
    balancing = run_balancing_engine(
        group_id=group_id,
        user_id=payload.user_id,
        app_users_count=max(60, payload.redirected_passengers * 8),
        options=engine_options,
        departure_ts=dep_ts,
        now_ts=now_ist,
        review_signals=review_signals,
        follow_mode=payload.follow_model,
        theta_redirect=theta,
    )

    naive_target = min(engine_options, key=lambda o: o["p90_load"] / max(1, o["capacity"]))
    naive_proj_pct = round(
        ((naive_target["p90_load"] + max(60, payload.redirected_passengers * 8) * cp_settings.FOLLOW_RATE)
         / max(1, naive_target["capacity"])) * 100.0,
        1,
    )
    bal_peak_pct = max((o["post_board_occ_pct"] for o in balancing["options"]), default=naive_proj_pct)

    return {
        "timestamp": now_ist.isoformat(),
        "last_updated": res["primary_decision"]["last_updated"],
        "freshness_status": res["primary_decision"]["freshness_status"],
        "data_type": res["primary_decision"]["measurement_type"],
        "source": "ChennaiGTFS + Live Feeds + Wardrop/LP Balancing Engine",
        **res,
        "crowd_relief": crowd_relief,
        "balancing": {
            **balancing,
            "kalman_review_count": len(review_signals),
            "naive_vs_balanced": {
                "naive_target_option": naive_target["label"],
                "naive_projected_peak_occ_pct": naive_proj_pct,
                "balanced_projected_peak_occ_pct": bal_peak_pct,
                "theta_redirect_pct": round(theta * 100.0, 1),
            },
        },
    }


@router.get("/reviews")
def get_reviews(route_uid: str | None = Query(default=None), db: Session = Depends(get_db)):
    q = select(PassengerFeedback).order_by(PassengerFeedback.created_at.desc()).limit(50)
    if route_uid:
        q = q.where(PassengerFeedback.route_uid == route_uid)
    rows = db.scalars(q).all()
    routes = {r.route_uid: r for r in db.scalars(select(Route).where(Route.route_uid.in_([x.route_uid for x in rows]))).all()} if rows else {}
    stops = {s.stop_uid: s for s in db.scalars(select(Stop).where(Stop.stop_uid.in_([x.stop_uid for x in rows]))).all()} if rows else {}
    rated = [r for r in rows if r.accuracy_feedback in ("higher", "as_predicted", "lower")]
    as_pred = sum(1 for r in rated if r.accuracy_feedback == "as_predicted")
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "last_updated": rows[0].created_at.isoformat() if rows else None,
        "freshness_status": "LIVE",
        "source": "CommutePulse Live Commuter Check-Ins (SQLite)",
        "data_type": "ordinal_commuter_feedback",
        "accuracy_summary": {
            "total_rated": len(rated),
            "as_predicted_count": as_pred,
            "higher_count": sum(1 for r in rated if r.accuracy_feedback == "higher"),
            "lower_count": sum(1 for r in rated if r.accuracy_feedback == "lower"),
            "accuracy_pct": round((as_pred / len(rated)) * 100.0, 1) if rated else None,
        },
        "reviews": [
            {
                "id": rev.id,
                "transport_mode": rev.transport_mode,
                "route_uid": rev.route_uid,
                "route_short_name": routes[rev.route_uid].short_name if rev.route_uid in routes else rev.route_uid,
                "stop_uid": rev.stop_uid,
                "stop_name": stops[rev.stop_uid].name if rev.stop_uid in stops else rev.stop_uid,
                "observation_time": rev.observation_time,
                "crowd_rating": rev.crowd_rating,
                "accuracy_feedback": rev.accuracy_feedback,
                "predicted_level": rev.predicted_level,
                "coach_note": rev.coach_note,
                "comment": rev.comment,
                "signal_type": rev.signal_type,
                "created_at": rev.created_at.isoformat(),
            }
            for rev in rows
        ],
    }


@router.post("/reviews", status_code=status.HTTP_201_CREATED)
def create_review(payload: ReviewCreate, request: Request, db: Session = Depends(get_db)):
    _check_rate_limit(request, "reviews", max_calls=15, window_sec=60)
    route = db.scalar(select(Route).where(Route.route_uid == payload.route_uid))
    stop = db.scalar(select(Stop).where(Stop.stop_uid == payload.stop_uid))
    if not route or not stop:
        raise HTTPException(status_code=404, detail="Invalid route_uid or stop_uid")

    cutoff = datetime.now(timezone.utc) - timedelta(seconds=30)
    dup = db.scalar(
        select(PassengerFeedback).where(
            PassengerFeedback.route_uid == payload.route_uid,
            PassengerFeedback.stop_uid == payload.stop_uid,
            PassengerFeedback.crowd_rating == payload.crowd_rating,
            PassengerFeedback.created_at >= cutoff,
        )
    )
    if dup is not None:
        raise HTTPException(status_code=429, detail="Duplicate submission within 30 seconds (anti-spam guard).")

    rev = PassengerFeedback(
        transport_mode=payload.transport_mode,
        route_uid=payload.route_uid,
        stop_uid=payload.stop_uid,
        observation_time=payload.observation_time,
        crowd_rating=payload.crowd_rating,
        accuracy_feedback=payload.accuracy_feedback,
        predicted_level=payload.predicted_level,
        coach_note=payload.coach_note,
        comment=payload.comment,
        signal_type="ordinal_commuter_feedback",
    )
    db.add(rev)
    db.commit()
    db.refresh(rev)
    return {
        "id": rev.id,
        "transport_mode": rev.transport_mode,
        "route_uid": rev.route_uid,
        "route_short_name": route.short_name,
        "stop_uid": rev.stop_uid,
        "stop_name": stop.name,
        "observation_time": rev.observation_time,
        "crowd_rating": rev.crowd_rating,
        "accuracy_feedback": rev.accuracy_feedback,
        "predicted_level": rev.predicted_level,
        "coach_note": rev.coach_note,
        "comment": rev.comment,
        "signal_type": rev.signal_type,
        "created_at": rev.created_at.isoformat(),
    }


def _serialize_prefs(prefs: NotificationPreference) -> dict:
    wa = WhatsAppNotifier.status()
    return {
        "whatsapp_pre_trip_enabled": prefs.whatsapp_pre_trip_enabled,
        "crowd_surge_enabled": prefs.crowd_surge_enabled,
        "rain_event_enabled": prefs.rain_event_enabled,
        "auto_multimodal_enabled": prefs.auto_multimodal_enabled,
        "departure_reminders_enabled": prefs.departure_reminders_enabled,
        "route_disruption_enabled": prefs.route_disruption_enabled,
        "morning_departure": prefs.morning_departure,
        "evening_departure": prefs.evening_departure,
        "whatsapp_opt_in": bool(prefs.whatsapp_opt_in),
        "whatsapp_phone_masked": prefs.whatsapp_phone_masked,
        "whatsapp_verified": bool(prefs.whatsapp_verified_at),
        "whatsapp_consent_ts": prefs.whatsapp_consent_ts.isoformat() if prefs.whatsapp_consent_ts else None,
        "alerts_sent_today": prefs.alerts_sent_today or 0,
        "daily_limit": cp_settings.ALERT_MAX_PER_DAY,
        "sample_template": WhatsAppNotifier.build_template_payload("08:15 Tambaram-Guindy", "Very High", "08:23 Service"),
        "whatsapp_status": wa["status"],
        "whatsapp_configured": wa["configured"],
        "whatsapp_note": wa["note"],
    }


@router.get("/alerts")
def get_alerts(db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
        db.commit()
        db.refresh(prefs)

    alerts = db.scalars(select(AlertRecord).where(AlertRecord.source.not_like("%WhatsApp%"))   # alerts reach commuters by email
        .order_by(AlertRecord.created_at.desc()).limit(30)).all()
    police_events = db.scalars(select(EventObservation).where(EventObservation.status == "active").limit(10)).all()

    enabled = {"email_alert"}
    if prefs.crowd_surge_enabled:
        enabled.add("crowd_surge")
    if prefs.departure_reminders_enabled:
        enabled.add("departure_reminder")
    if prefs.route_disruption_enabled:
        enabled.add("route_disruption")
    if prefs.auto_multimodal_enabled:
        enabled.add("alternative_departure")

    items = [
        {
            "id": a.id,
            "category": a.category,
            "severity": a.severity,
            "title": a.title,
            "message": a.message,
            "route_uid": a.route_uid,
            "source": a.source,
            "created_at": a.created_at.isoformat(),
            "is_read": a.is_read,
        }
        for a in alerts
        if a.category in enabled
    ]

    if prefs.route_disruption_enabled:
        for ev in police_events:
            items.append(
                {
                    "id": 10000 + ev.id,
                    "category": "route_disruption",
                    "severity": "warning" if ev.severity >= 0.6 else "info",
                    "title": ev.title,
                    "message": ev.description[:280],
                    "route_uid": None,
                    "source": ev.source,
                    "created_at": ev.source_timestamp.isoformat(),
                    "is_read": False,
                }
            )

    return {
        "timestamp": datetime.now(IST).isoformat(),
        "last_updated": items[0]["created_at"] if items else None,
        "freshness_status": "LIVE",
        "source": "Greater Chennai Traffic Police + CommutePulse Alerts",
        "data_type": "alerts",
        "alerts": items,
        "preferences": _serialize_prefs(prefs),
    }


@router.post("/alerts/preferences")
def update_alert_preferences(payload: AlertPreferencesUpdate, db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(prefs, k, v)
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(prefs)
    return _serialize_prefs(prefs)


def _normalize_whatsapp_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if phone.strip().startswith("+"):
        normalized = "+" + digits
    elif len(digits) == 10:
        normalized = "+91" + digits
    else:
        normalized = "+" + digits
    if len(normalized) < 9 or len(normalized) > 16:
        raise HTTPException(status_code=422, detail="Enter a valid international WhatsApp phone number.")
    return normalized


@router.post("/alerts/whatsapp/start-verification")
def start_whatsapp_verification(payload: WhatsAppStartVerificationRequest, db: Session = Depends(get_db)):
    if not payload.consent:
        raise HTTPException(status_code=400, detail="Explicit WhatsApp consent is required.")
    phone = _normalize_whatsapp_phone(payload.phone_number)
    phone_hash = WhatsAppNotifier.hash_phone(phone)
    otp = f"{secrets.randbelow(900000) + 100000}"
    now = datetime.now(timezone.utc)
    verification = WhatsAppVerification(
        phone_hash=phone_hash,
        otp_hash=hashlib.sha256(otp.encode()).hexdigest(),
        expires_at=now + timedelta(minutes=10),
        attempts=0,
        consent_ts=now,
    )
    db.add(verification)
    db.commit()
    dispatch = WhatsAppNotifier.send_verification_code(phone, otp)
    return {
        "verification_started": dispatch["delivered"],
        "provider_status": dispatch["status"],
        "detail": dispatch["detail"],
        "provider_message_id": dispatch["provider_message_id"],
        "phone_masked": "+" + phone.lstrip("+")[:2] + "••••••" + phone[-4:],
    }


@router.post("/alerts/whatsapp/verify")
def verify_whatsapp_number(payload: WhatsAppVerifyRequest, db: Session = Depends(get_db)):
    phone = _normalize_whatsapp_phone(payload.phone_number)
    phone_hash = WhatsAppNotifier.hash_phone(phone)
    verification = db.scalar(
        select(WhatsAppVerification)
        .where(
            WhatsAppVerification.phone_hash == phone_hash,
            WhatsAppVerification.verified_at.is_(None),
        )
        .order_by(WhatsAppVerification.created_at.desc())
    )
    if verification is None:
        raise HTTPException(status_code=404, detail="Start WhatsApp verification first.")
    if verification.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Verification code has expired.")
    if verification.attempts >= 5:
        raise HTTPException(status_code=429, detail="Too many incorrect verification attempts.")
    if verification.otp_hash != hashlib.sha256(payload.otp.encode()).hexdigest():
        verification.attempts += 1
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect verification code.")
    verification.verified_at = datetime.now(timezone.utc)
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
    prefs.whatsapp_phone_hash = phone_hash
    prefs.whatsapp_phone_masked = "+" + phone.lstrip("+")[:2] + "••••••" + phone[-4:]
    prefs.whatsapp_consent_ts = verification.consent_ts
    prefs.whatsapp_verified_at = verification.verified_at
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"verified": True, "phone_masked": prefs.whatsapp_phone_masked}


@router.get("/alerts/whatsapp/status")
def whatsapp_status(db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference))
    provider = WhatsAppNotifier.status()
    return {
        **provider,
        "consent": bool(prefs and prefs.whatsapp_consent_ts),
        "verified": bool(prefs and prefs.whatsapp_verified_at),
        "enabled": bool(prefs and prefs.whatsapp_opt_in),
        "phone_masked": prefs.whatsapp_phone_masked if prefs else None,
    }


@router.post("/alerts/whatsapp/preference")
def update_whatsapp_preference(payload: WhatsAppPreferenceRequest, db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
    if payload.enabled and (prefs.whatsapp_verified_at is None or prefs.whatsapp_phone_hash is None):
        raise HTTPException(status_code=409, detail="Verify the WhatsApp number before enabling notifications.")
    prefs.whatsapp_opt_in = payload.enabled
    prefs.whatsapp_pre_trip_enabled = payload.enabled
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(prefs)
    return _serialize_prefs(prefs)


@router.post("/alerts/subscribe")
def subscribe_whatsapp_alerts(payload: WhatsAppSubscribeRequest, db: Session = Depends(get_db)):
    if not payload.consent:
        raise HTTPException(status_code=400, detail="Explicit opt-in consent=true is required before storing subscription.")
    phone = _normalize_whatsapp_phone(payload.phone_number)
    phone_hash = WhatsAppNotifier.hash_phone(phone)
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
    if prefs.whatsapp_phone_hash != phone_hash or prefs.whatsapp_verified_at is None:
        raise HTTPException(status_code=409, detail="Complete phone-number OTP verification before subscribing.")
    prefs.whatsapp_opt_in = True
    prefs.whatsapp_phone_hash = WhatsAppNotifier.hash_phone(payload.phone_number)
    prefs.whatsapp_consent_ts = datetime.now(timezone.utc)
    prefs.whatsapp_pre_trip_enabled = True
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(prefs)
    return {
        "subscribed": True,
        "whatsapp_phone_hash": prefs.whatsapp_phone_hash[:12] + "...",
        **_serialize_prefs(prefs),
    }


@router.get("/webhook/whatsapp")
def verify_whatsapp_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    settings = get_settings()
    if hub_mode == "subscribe" and hub_challenge:
        if hub_verify_token and hub_verify_token != settings.whatsapp_verify_token:
            raise HTTPException(status_code=403, detail="Invalid hub.verify_token")
        return {"hub.challenge": hub_challenge, "status": "verified"}
    return {"status": "ready", **WhatsAppNotifier.status()}


@router.post("/webhook/whatsapp")
def receive_whatsapp_webhook(body: dict, db: Session = Depends(get_db)):
    events_logged = 0
    if isinstance(body, dict):
        # Parse Meta Cloud API webhook entries
        for entry in body.get("entry") or []:
            for ch in (entry.get("changes") or []):
                val = ch.get("value") or {}
                for msg in (val.get("messages") or []):
                    txt = (msg.get("text") or {}).get("body") or str(msg.get("type") or "reply")
                    db.add(
                        AlertRecord(
                            category="departure_reminder",
                            severity="info",
                            title="WhatsApp Commuter Reply Received",
                            message=f"Inbound message ({txt[:140]})",
                            source="Meta WhatsApp Webhook",
                        )
                    )
                    events_logged += 1
                for st in (val.get("statuses") or []):
                    db.add(
                        AlertRecord(
                            category="departure_reminder",
                            severity="info",
                            title=f"WhatsApp Delivery Status: {st.get('status', 'unknown')}",
                            message=f"Message ID {st.get('id', '')} status updated to {st.get('status', '')}.",
                            source="Meta WhatsApp Webhook",
                        )
                    )
                    events_logged += 1
    if events_logged:
        db.commit()
    return {
        "received": True,
        "events_logged": events_logged,
        "timestamp": datetime.now(IST).isoformat(),
        "whatsapp_configured": get_settings().whatsapp_configured,
        "entries": len(body.get("entry", [])) if isinstance(body, dict) else 0,
    }


@router.post("/alerts/whatsapp-config")
def save_whatsapp_config(payload: WhatsAppConfigSaveRequest, db: Session = Depends(get_db)):
    if payload.provider == "meta" and not (payload.meta_access_token.strip() and payload.meta_phone_number_id.strip()):
        raise HTTPException(status_code=422, detail="Meta Cloud API requires both Access Token and Phone Number ID.")
    if payload.provider == "twilio" and not (
        payload.twilio_account_sid.strip() and payload.twilio_auth_token.strip() and payload.twilio_whatsapp_from.strip()
    ):
        raise HTTPException(status_code=422, detail="Twilio WhatsApp requires Account SID, Auth Token, and From number.")

    WhatsAppNotifier.persist_env_config(
        provider=payload.provider,
        meta_access_token=payload.meta_access_token,
        meta_phone_number_id=payload.meta_phone_number_id,
        twilio_account_sid=payload.twilio_account_sid,
        twilio_auth_token=payload.twilio_auth_token,
        twilio_whatsapp_from=payload.twilio_whatsapp_from,
        whatsapp_verify_token=payload.whatsapp_verify_token,
    )
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference()
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return {"saved": True, **_serialize_prefs(prefs)}


@router.post("/alerts/whatsapp-test")
def test_whatsapp_alert(payload: WhatsAppTestRequest, db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference))
    if prefs is None:
        prefs = NotificationPreference(
            whatsapp_opt_in=True,
            whatsapp_phone_hash=WhatsAppNotifier.hash_phone(payload.phone_number),
            whatsapp_consent_ts=datetime.now(timezone.utc),
        )
        db.add(prefs)
        db.commit()
        db.refresh(prefs)

    override = {
        "provider": payload.provider,
        "meta_access_token": payload.meta_access_token,
        "meta_phone_number_id": payload.meta_phone_number_id,
        "twilio_account_sid": payload.twilio_account_sid,
        "twilio_auth_token": payload.twilio_auth_token,
        "twilio_whatsapp_from": payload.twilio_whatsapp_from,
    }
    dispatch = WhatsAppNotifier.send_pre_trip_nudge(
        prefs=prefs,
        trip_label=payload.trip_label,
        level=payload.level,
        alternative=payload.alternative,
        occupancy_delta=payload.occupancy_delta,
        inside_lock_window=payload.inside_lock_window,
        severe_event=payload.severe_event,
        phone_number=payload.phone_number,
        override_creds=override,
        use_template=payload.use_template,
        template_name=payload.template_name,
    )
    db.add(
        AlertRecord(
            category="departure_reminder",
            severity="warning" if not dispatch["delivered"] else "info",
            title=f"WhatsApp Pre-Trip Nudge ({dispatch['status']})",
            message=dispatch["template"]["rendered_preview"],
            route_uid=None,
            source="WhatsApp Cloud/Twilio Adapter" if dispatch["delivered"] else "WhatsApp Rule Simulator (SIMULATED)",
        )
    )
    db.commit()
    db.refresh(prefs)
    return {
        "timestamp": datetime.now(IST).isoformat(),
        **dispatch,
        "preferences": _serialize_prefs(prefs),
    }


@router.get("/weather")
def get_live_weather(prefer_live: bool = Query(default=False)):
    return get_chennai_live_weather(prefer_live=prefer_live)


def _etm_route_stops(db: Session, route_uid: str) -> list[dict]:
    rows = db.execute(
        select(StopTime.stop_sequence, Stop.stop_uid, Stop.name)
        .join(Trip, Trip.trip_uid == StopTime.trip_uid)
        .join(Stop, Stop.stop_uid == StopTime.stop_uid)
        .where(Trip.route_uid == route_uid, Trip.transport_mode == "bus")
        .distinct()
        .order_by(StopTime.stop_sequence, Stop.name)
    ).all()
    by_uid: dict[str, dict] = {}
    for sequence, stop_uid, name in rows:
        by_uid.setdefault(str(stop_uid), {"sequence": int(sequence), "stop_uid": str(stop_uid), "name": name})
    return sorted(by_uid.values(), key=lambda stop: stop["sequence"])


def _etm_state_payload(db: Session, state: EtmTripState, route: Route, stops: list[dict]) -> dict:
    current_index = next(
        (i for i, stop in enumerate(stops) if stop["stop_uid"] == state.current_stop_uid),
        0,
    )
    current = stops[current_index] if stops else {
        "sequence": 0,
        "stop_uid": state.current_stop_uid,
        "name": "Assigned stop",
    }
    return {
        "bus_id": state.bus_id,
        "trip_uid": state.trip_uid,
        "route_uid": route.route_uid,
        "route_short_name": route.short_name,
        "route_long_name": route.long_name,
        "capacity": state.capacity,
        "current_stop": current,
        "upcoming_stops": stops[current_index + 1:],
        "stops": stops,
        "onboard_passengers": state.onboard_passengers,
        "occupancy_pct": state.occupancy_pct,
        "crowd_level": state.crowd_level,
        "waiting_passengers": state.waiting_passengers,
        "left_behind_passengers": state.left_behind_passengers,
        "available_capacity": max(0, state.capacity - state.onboard_passengers),
        "measurement_type": "conductor_recorded",
        "is_simulated": False,
        "updated_at": state.updated_at.isoformat(),
    }


@router.get("/etm/buses")
def list_etm_buses(
    conductor: CommuterProfile = Depends(require_conductor),
    db: Session = Depends(get_db),
):
    vehicles = db.scalars(
        select(Vehicle).where(Vehicle.transport_mode == "bus").order_by(Vehicle.vehicle_uid)
    ).all()
    buses = []
    for vehicle in vehicles:
        _check_conductor_bus(conductor, vehicle.vehicle_uid)
        route = db.scalar(select(Route).where(Route.route_uid == vehicle.route_uid)) if vehicle.route_uid else None
        if route is None:
            route = db.scalar(
                select(Route).where(Route.transport_mode == "bus").order_by(Route.short_name, Route.id)
            )
        stops = _etm_route_stops(db, route.route_uid) if route else []
        if not route:
            continue
        state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == vehicle.vehicle_uid))
        if state is None:
            state = EtmTripState(
                bus_id=vehicle.vehicle_uid,
                trip_uid=f"cp-trip-{vehicle.vehicle_uid}-{uuid.uuid4().hex}",
                route_uid=route.route_uid,
                current_stop_uid=stops[0]["stop_uid"] if stops else "",
                onboard_passengers=0,
                capacity=vehicle.assumed_capacity or route.assumed_capacity or 65,
                waiting_passengers=0,
                left_behind_passengers=0,
                occupancy_pct=0.0,
                crowd_level="low",
            )
            db.add(state)
            db.flush()
        buses.append(_etm_state_payload(db, state, route, stops))
    db.commit()
    return {"timestamp": datetime.now(IST).isoformat(), "data_type": "conductor_recorded", "buses": buses}


@router.post("/etm/trips/start")
def start_etm_trip(
    payload: EtmTripStartRequest,
    conductor: CommuterProfile = Depends(require_conductor),
    db: Session = Depends(get_db),
):
    _check_conductor_bus(conductor, payload.bus_id)
    vehicle = db.scalar(select(Vehicle).where(Vehicle.vehicle_uid == payload.bus_id, Vehicle.transport_mode == "bus"))
    route = db.scalar(select(Route).where(Route.route_uid == payload.route_uid, Route.transport_mode == "bus"))
    if vehicle is None or route is None:
        raise HTTPException(status_code=404, detail="Bus or route not found")
    if vehicle.route_uid and vehicle.route_uid != route.route_uid:
        raise HTTPException(status_code=409, detail="Bus is not assigned to this route")
    stops = _etm_route_stops(db, route.route_uid)
    if not stops:
        raise HTTPException(status_code=404, detail="Route has no ordered stops")
    trip_uid = payload.trip_uid or f"cp-trip-{payload.bus_id}-{uuid.uuid4().hex}"
    state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == payload.bus_id))
    if state is None:
        state = EtmTripState(
            bus_id=payload.bus_id,
            trip_uid=trip_uid,
            route_uid=route.route_uid,
            current_stop_uid=stops[0]["stop_uid"],
            onboard_passengers=0,
            capacity=vehicle.assumed_capacity or route.assumed_capacity or 65,
            waiting_passengers=0,
            left_behind_passengers=0,
            occupancy_pct=0.0,
            crowd_level="low",
        )
        db.add(state)
    else:
        state.trip_uid = trip_uid
        state.route_uid = route.route_uid
        state.current_stop_uid = stops[0]["stop_uid"]
        state.onboard_passengers = 0
        state.waiting_passengers = 0
        state.left_behind_passengers = 0
        state.occupancy_pct = 0.0
        state.crowd_level = "low"
        state.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(state)
    return {"status": "started", "state": _etm_state_payload(db, state, route, stops)}


@router.get("/etm/state")
def etm_state(
    bus_id: str = Query(...),
    conductor: CommuterProfile = Depends(require_conductor),
    db: Session = Depends(get_db),
):
    _check_conductor_bus(conductor, bus_id)
    state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == bus_id))
    if state is None:
        raise HTTPException(status_code=404, detail="Bus state not found")
    route = db.scalar(select(Route).where(Route.route_uid == state.route_uid))
    if route is None:
        raise HTTPException(status_code=404, detail="Assigned route not found")
    return _etm_state_payload(db, state, route, _etm_route_stops(db, route.route_uid))


@router.post("/etm/ticket")
def issue_etm_ticket(
    payload: EtmTicketRequest,
    conductor: CommuterProfile = Depends(require_conductor),
    db: Session = Depends(get_db),
):
    _check_conductor_bus(conductor, payload.bus_id)
    route = db.scalar(select(Route).where(Route.route_uid == payload.route_uid, Route.transport_mode == "bus"))
    vehicle = db.scalar(select(Vehicle).where(Vehicle.vehicle_uid == payload.bus_id, Vehicle.transport_mode == "bus"))
    if route is None or vehicle is None:
        raise HTTPException(status_code=404, detail="Bus or route not found")
    if vehicle.route_uid and vehicle.route_uid != route.route_uid:
        raise HTTPException(status_code=409, detail="Bus is not assigned to this route")
    state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == payload.bus_id))
    if state is None or state.trip_uid != payload.trip_uid:
        raise HTTPException(status_code=409, detail="Trip is not active for this bus")
    if state.route_uid != route.route_uid:
        raise HTTPException(status_code=409, detail="Trip route does not match the requested route")

    stops = _etm_route_stops(db, route.route_uid)
    stop_uids = [stop["stop_uid"] for stop in stops]
    if payload.from_stop_uid not in stop_uids or payload.to_stop_uid not in stop_uids:
        raise HTTPException(status_code=400, detail="Boarding or destination stop is not on this route")
    if stop_uids.index(payload.to_stop_uid) <= stop_uids.index(payload.from_stop_uid):
        raise HTTPException(status_code=400, detail="Destination must be after the boarding stop")

    event_id = payload.event_id or str(uuid.uuid4())
    existing = db.scalar(select(EtmTicketEvent).where(EtmTicketEvent.event_id == event_id))
    if existing:
        if existing.bus_id != payload.bus_id or existing.trip_uid != payload.trip_uid:
            raise HTTPException(status_code=409, detail="Event ID belongs to a different bus trip")
        return {"status": "duplicate_ignored", "ticket": {"event_id": event_id}, "state": _etm_state_payload(db, state, route, stops)}

    available = max(0, state.capacity - state.onboard_passengers)
    if payload.passenger_count > available:
        state.waiting_passengers += payload.passenger_count
        state.left_behind_passengers += payload.passenger_count
        state.updated_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"Capacity exceeded. {payload.passenger_count} passengers left behind; no ticket issued.",
        )

    state.onboard_passengers += payload.passenger_count
    state.waiting_passengers = max(0, state.waiting_passengers - payload.passenger_count)
    state.occupancy_pct = round(state.onboard_passengers / max(1, state.capacity) * 100.0, 1)
    state.crowd_level = "low" if state.occupancy_pct < 50 else "medium" if state.occupancy_pct < 80 else "high"
    state.updated_at = datetime.now(timezone.utc)
    db.add(EtmTicketEvent(
        event_id=event_id,
        bus_id=payload.bus_id,
        trip_uid=payload.trip_uid,
        route_uid=route.route_uid,
        from_stop_uid=payload.from_stop_uid,
        to_stop_uid=payload.to_stop_uid,
        passenger_count=payload.passenger_count,
        payment_mode=payload.payment_mode,
        is_simulated=False,
        measurement_type="conductor_recorded",
        source="commutepulse_etm",
    ))
    db.flush()

    phys = propagate_queue_and_occupancy(
        crowd_pressure_index=state.occupancy_pct,
        assumed_capacity=state.capacity,
        capacity_basis="verified_etm_ticket_count",
        headway_min=10.0,
        horizon_minutes=0,
        verified_onboard=state.onboard_passengers,
        verified_waiting=state.waiting_passengers,
        verified_left_behind=state.left_behind_passengers,
    )
    state.occupancy_pct = phys.estimated_occupancy_pct
    state.crowd_level = phys.crowd_level
    db.add(CrowdPrediction(
        route_uid=route.route_uid,
        stop_uid=payload.from_stop_uid,
        transport_mode="bus",
        horizon_minutes=0,
        crowd_pressure_index=state.occupancy_pct,
        estimated_occupancy_pct=state.occupancy_pct,
        crowd_level=state.crowd_level,
        measurement_type="conductor_recorded",
        confidence=1.0,
        model_version="etm-v1-verified",
        source="CommutePulse ETM ticket event + existing physics",
    ))
    db.commit()
    db.refresh(state)
    return {
        "status": "issued",
        "ticket": {
            "event_id": event_id,
            "passenger_count": payload.passenger_count,
            "payment_mode": payload.payment_mode,
        },
        "state": _etm_state_payload(db, state, route, stops),
        "physics": {
            "onboard_passengers_v": phys.onboard_passengers_v,
            "waiting_passengers_p": phys.waiting_passengers_p,
            "vehicle_capacity": phys.vehicle_capacity,
            "estimated_occupancy_pct": phys.estimated_occupancy_pct,
            "explanation": phys.explanation,
        },
    }


@router.post("/etm/next-stop")
def etm_next_stop(
    payload: EtmBusActionRequest,
    conductor: CommuterProfile = Depends(require_conductor),
    db: Session = Depends(get_db),
):
    _check_conductor_bus(conductor, payload.bus_id)
    state = db.scalar(select(EtmTripState).where(EtmTripState.bus_id == payload.bus_id))
    if state is None:
        raise HTTPException(status_code=404, detail="Bus state not found")
    if payload.trip_uid is not None and payload.trip_uid != state.trip_uid:
        raise HTTPException(status_code=409, detail="Trip is not active for this bus")
    route = db.scalar(select(Route).where(Route.route_uid == state.route_uid))
    if route is None:
        raise HTTPException(status_code=404, detail="Assigned route not found")
    stops = _etm_route_stops(db, route.route_uid)
    if not stops:
        raise HTTPException(status_code=404, detail="No assigned route stops found")
    index = next((i for i, stop in enumerate(stops) if stop["stop_uid"] == state.current_stop_uid), 0)
    if index >= len(stops) - 1:
        return {"status": "final_stop", "state": _etm_state_payload(db, state, route, stops)}

    state.current_stop_uid = stops[index + 1]["stop_uid"]
    alighting = db.scalars(
        select(EtmTicketEvent).where(
            EtmTicketEvent.bus_id == payload.bus_id,
            EtmTicketEvent.trip_uid == state.trip_uid,
            EtmTicketEvent.to_stop_uid == state.current_stop_uid,
            EtmTicketEvent.alighted_at.is_(None),
        )
    ).all()
    alighted_count = sum(ticket.passenger_count for ticket in alighting)
    if alighted_count:
        now = datetime.now(timezone.utc)
        for ticket in alighting:
            ticket.alighted_at = now
            ticket.alighted_stop_uid = state.current_stop_uid
        state.onboard_passengers = max(0, state.onboard_passengers - alighted_count)

    state.occupancy_pct = round(state.onboard_passengers / max(1, state.capacity) * 100.0, 1)
    state.crowd_level = "low" if state.occupancy_pct < 50 else "medium" if state.occupancy_pct < 80 else "high"
    state.updated_at = datetime.now(timezone.utc)
    phys = propagate_queue_and_occupancy(
        crowd_pressure_index=state.occupancy_pct,
        assumed_capacity=state.capacity,
        capacity_basis="verified_etm_ticket_count",
        headway_min=10.0,
        horizon_minutes=0,
        verified_onboard=state.onboard_passengers,
        verified_waiting=state.waiting_passengers,
        verified_left_behind=state.left_behind_passengers,
    )
    state.occupancy_pct = phys.estimated_occupancy_pct
    state.crowd_level = phys.crowd_level
    db.add(CrowdPrediction(
        route_uid=route.route_uid,
        stop_uid=state.current_stop_uid,
        transport_mode="bus",
        horizon_minutes=0,
        crowd_pressure_index=state.occupancy_pct,
        estimated_occupancy_pct=state.occupancy_pct,
        crowd_level=state.crowd_level,
        measurement_type="conductor_recorded",
        confidence=1.0,
        model_version="etm-v1-verified",
        source="CommutePulse ETM alighting event + existing physics",
    ))
    db.commit()
    db.refresh(state)
    return {
        "status": "moved",
        "alighted_count": alighted_count,
        "state": _etm_state_payload(db, state, route, stops),
    }


@router.get("/buses/intelligence")
def get_bus_intelligence(prefer_live: bool = Query(default=False)):
    return get_reclaim_bus_intelligence(prefer_live=prefer_live)


@router.get("/disruption/metering")
def get_disruption_metering(
    waiting: float = Query(default=300.0, ge=0.0, le=10000.0),
    arrival_rate: float = Query(default=40.0, ge=0.0, le=500.0),
    disruption_min: float = Query(default=20.0, ge=1.0, le=180.0),
):
    plan = metering_plan(
        waiting=waiting,
        arrival_rate=arrival_rate,
        disruption_min=disruption_min,
        backups=[
            {"name": "Parallel MTC Express Bus", "spare_seats": 30, "headway_min": 5},
            {"name": "CMRL / MRTS Feeder Rail", "spare_seats": 100, "headway_min": 4},
            {"name": "Special Relief Shuttle", "spare_seats": 60, "headway_min": 10},
        ],
    )
    nearby = filter_nearby_alternatives(
        [
            {"option_id": "Bus 12E (Same Stop)", "room": 80, "distance_m": 0},
            {"option_id": "Nearest Metro Station", "room": 400, "distance_m": 350},
            {"option_id": "Farther Suburban Hub", "room": 600, "distance_m": 900},
        ],
        time_left_min=6.0,
    )
    return {"timestamp": datetime.now(IST).isoformat(), "source": "simulated", "metering": plan, "nearby_reach": nearby}


@router.get("/events/release")
def get_event_release(
    attendees: int = Query(default=20000, ge=500, le=100000),
    transit_share: float = Query(default=0.40, ge=0.05, le=0.95),
    tau_min: float = Query(default=30.0, ge=5.0, le=120.0),
):
    return event_fading_arrivals(attendees=attendees, transit_share=transit_share, tau_min=tau_min)


@router.get("/sim/compare")
def simulation_comparison():
    q_report_path = Path(__file__).resolve().parents[3] / "intelligence" / "models" / "quantile_eval_report.json"
    quantile_report = json.loads(q_report_path.read_text(encoding="utf-8")) if q_report_path.exists() else None
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "source": "simulated",
        "disclaimer": (
            "Quantile demand model (p10/p50/p90), Section 12/21 worked table, 100-seed Monte Carlo comparison, "
            "and 5/20/60% adoption & damping analysis run on reproducible simulated Chennai transit demand."
        ),
        "worked_scenario": run_section21_worked_scenario(),
        "monte_carlo_100": run_monte_carlo_comparison(n_seeds=100),
        "adoption_and_damping": run_adoption_and_damping_analysis(),
        "quantile_model_report": quantile_report,
    }


@router.get("/model/status")
def model_status(db: Session = Depends(get_db)):
    versions = db.scalars(select(ModelVersion).order_by(ModelVersion.id.desc())).all()
    latest_by_task = {}
    for v in versions:
        if v.model_task not in latest_by_task:
            latest_by_task[v.model_task] = {
                "model_task": v.model_task,
                "version": v.version,
                "algorithm": v.algorithm,
                "dataset_name": v.dataset_name,
                "training_records": v.training_records,
                "val_mae": v.val_mae,
                "test_mae": v.test_mae,
                "test_rmse": v.test_rmse,
                "test_r2": v.test_r2,
                "status": v.status,
                "deployment_status": v.deployment_status,
                "trained_at": v.trained_at.isoformat(),
                "notes": v.notes,
            }

    counts = {
        "routes": db.scalar(select(func.count(Route.id))) or 0,
        "stops": db.scalar(select(func.count(Stop.id))) or 0,
        "trips": db.scalar(select(func.count(Trip.id))) or 0,
        "vehicle_observations": db.scalar(select(func.count(VehicleObservation.id))) or 0,
        "trip_updates": db.scalar(select(func.count(TripUpdateRecord.id))) or 0,
        "traffic_observations": db.scalar(select(func.count(TrafficObservation.id))) or 0,
        "weather_observations": db.scalar(select(func.count(WeatherObservation.id))) or 0,
        "ridership_observations": db.scalar(select(func.count(RidershipObservation.id))) or 0,
        "passenger_feedback": db.scalar(select(func.count(PassengerFeedback.id))) or 0,
    }
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "last_updated": datetime.now(IST).isoformat(),
        "freshness_status": "LIVE",
        "source": "CommutePulse Model Registry",
        "data_type": "model_status",
        "record_counts": counts,
        "models_by_task": latest_by_task,
    }


@router.get("/model/metrics")
def model_metrics(db: Session = Depends(get_db)):
    rows = db.scalars(select(ModelMetric).order_by(ModelMetric.id.desc())).all()
    report = json.loads(TRAINING_REPORT_PATH.read_text(encoding="utf-8")) if TRAINING_REPORT_PATH.exists() else {}
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "last_updated": report.get("generated_at"),
        "freshness_status": "HISTORICAL",
        "source": "Chronological Real-Data Evaluation (MTC TripUpdates & Traffic Speeds)",
        "data_type": "evaluation_metrics",
        "metrics": [
            {
                "model_task": m.model_task,
                "model_version": m.model_version,
                "algorithm": m.algorithm,
                "split_name": m.split_name,
                "mae": m.mae,
                "rmse": m.rmse,
                "r2": m.r2,
                "mape_safe": m.mape_safe,
                "sample_count": m.sample_count,
                "is_real_data": m.is_real_data,
            }
            for m in rows
        ],
        "report": report,
    }


@router.get("/model/versions")
def model_versions(db: Session = Depends(get_db)):
    rows = db.scalars(select(ModelVersion).order_by(ModelVersion.id.desc())).all()
    return [
        {
            "id": v.id,
            "model_task": v.model_task,
            "version": v.version,
            "algorithm": v.algorithm,
            "dataset_name": v.dataset_name,
            "training_records": v.training_records,
            "val_mae": v.val_mae,
            "test_mae": v.test_mae,
            "test_rmse": v.test_rmse,
            "test_r2": v.test_r2,
            "status": v.status,
            "deployment_status": v.deployment_status,
            "artifact_path": v.artifact_path,
            "trained_at": v.trained_at.isoformat(),
            "notes": v.notes,
        }
        for v in rows
    ]


@router.get("/model/training-runs")
def model_training_runs(db: Session = Depends(get_db)):
    rows = db.scalars(select(TrainingRun).order_by(TrainingRun.id.desc()).limit(30)).all()
    return [
        {
            "id": r.id,
            "model_task": r.model_task,
            "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "status": r.status,
            "trigger_reason": r.trigger_reason,
            "candidate_version": r.candidate_version,
            "promoted": r.promoted,
            "message": r.message,
        }
        for r in rows
    ]


@router.post("/model/train")
def trigger_training(
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-Key header.")
    report = run_full_training(db)
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "status": "completed",
        "report": report,
    }


@router.post("/simulator/scenario")
def set_simulator_scenario(payload: ScenarioUpdateRequest, db: Session = Depends(get_db)):
    simulation_state.scenario = payload.scenario
    if payload.load_guard_max_occupancy_pct is not None:
        simulation_state.load_guard_max_occupancy_pct = payload.load_guard_max_occupancy_pct

    if payload.scenario != "normal":
        titles = {
            "heavy_rain": ("SIMULATED: Heavy Rainfall Surge", "Simulated monsoon downpour (+22mm) increasing bus delays & Metro/MRTS demand.", "MTC:21G"),
            "chepauk_cricket": ("SIMULATED: Chepauk Cricket Event Spillover", "Simulated post-match crowd surge near Chepauk, Beach & Guindy corridors.", "SRR:MRTS"),
            "service_delay": ("SIMULATED: Unexpected Service Delay", "Simulated +7m headway disruption triggering Load Guard rerouting.", "MTC:102"),
        }
        t, msg, ruid = titles[payload.scenario]
        db.add(
            AlertRecord(
                category="crowd_surge",
                severity="critical" if payload.scenario == "chepauk_cricket" else "warning",
                title=t,
                message=msg,
                route_uid=ruid,
                source="CommutePulse Scenario Simulator (SIMULATED)",
            )
        )
        db.commit()

    refresh_crowd_model_cache(db, scenario=simulation_state.scenario)
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "freshness_status": "SIMULATED" if payload.scenario != "normal" else "LIVE",
        **simulation_state.to_dict(),
    }


@router.get("/corridor/compare")
def compare_corridor_modes(
    origin: str = Query(..., min_length=2),
    destination: str = Query(..., min_length=2),
    departure_time: str = Query(default="08:30"),
    horizon_minutes: int = Query(default=15, ge=0, le=120),
    db: Session = Depends(get_db),
):
    """Compares valid Bus, Metro, Suburban Train, and Mixed Bus+Rail options for Crowd Map Compare Modes."""
    modes_to_check = [
        ("bus", "Bus"),
        ("metro", "Metro"),
        ("suburban_train", "Suburban Train"),
        ("bus_metro", "Bus + Metro"),
        ("bus_suburban", "Bus + Suburban Train"),
    ]
    comparisons = []
    for m_key, m_label in modes_to_check:
        rec = compute_smart_recommendations(
            db=db,
            origin=origin.strip(),
            destination=destination.strip(),
            transport_mode=m_key,
            preference="least_crowded",
            departure_time=departure_time,
            horizon_minutes=horizon_minutes,
            scenario=simulation_state.scenario,
        )
        p = rec.get("primary_decision")
        comparisons.append(
            {
                "mode_key": m_key,
                "mode_label": m_label,
                "available": bool(rec.get("route_available") and p),
                "message": rec.get("honest_status_message"),
                "option": p,
            }
        )
    return {
        "timestamp": datetime.now(IST).isoformat(),
        "origin": origin.strip(),
        "destination": destination.strip(),
        "departure_time": departure_time,
        "comparisons": comparisons,
    }


# ------------------------------------------------------------------
# COMMUTER SIGN-IN, PROFILE & SAVED JOURNEYS (Privacy-preserving)
# ------------------------------------------------------------------

@router.post("/auth/conductor/grant")
def grant_conductor_role(
    payload: ConductorGrantRequest,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not x_admin_key or secrets.compare_digest(x_admin_key, settings.admin_api_key) is False:
        raise HTTPException(status_code=403, detail="Admin authorization required")
    profile = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == payload.user_uid))
    if profile is None:
        raise HTTPException(status_code=404, detail="Commuter profile not found")
    profile.role = payload.role
    profile.conductor_bus_ids_json = json.dumps(sorted(set(payload.conductor_bus_ids)))
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(profile)
    return {"status": "updated", "profile": _serialize_profile(profile)}


@router.post("/auth/login")
def commuter_login(payload: LoginRequest, db: Session = Depends(get_db)):
    if not payload.phone_number and not payload.email:
        raise HTTPException(status_code=422, detail="Please enter a mobile number or email address.")
    found = find_account(db, payload.phone_number, payload.email)
    if found is None:
        raise HTTPException(status_code=404, detail="No account found with these details. Please sign up first.")
    if found.password_hash is None:
        _set_first_password(db, found, payload)
    elif login_paused(found.user_uid):
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong passwords. Please try again in {cp_settings.LOGIN_PAUSE_MINUTES} minutes.",
        )
    elif not password_matches(payload.password, found.password_hash):
        note_wrong_password(found.user_uid)
        raise HTTPException(status_code=401, detail="That password is not right. Please try again.")
    forget_wrong_passwords(found.user_uid)
    access_token = _create_auth_session(db, found.user_uid)
    return {
        "signed_in": True,
        "auth_mode": found.auth_mode,
        "access_token": access_token,
        "profile": _serialize_profile(found),
    }


def _set_first_password(db: Session, profile: CommuterProfile, payload: LoginRequest) -> None:
    """Accounts made before passwords get one at their next log in, once the commuter has confirmed it."""
    if not payload.set_password:
        raise HTTPException(status_code=409, detail="Your account has no password yet. Choose one to keep it safe.")
    if len(payload.password) < cp_settings.PASSWORD_MIN_LENGTH:
        raise HTTPException(status_code=422, detail=f"Use at least {cp_settings.PASSWORD_MIN_LENGTH} characters for your password.")
    profile.password_hash = hash_password(payload.password)
    profile.auth_mode = "password"
    db.commit()


@router.post("/auth/signin")
def commuter_signin(payload: SignInRequest, db: Session = Depends(get_db)):
    if not payload.privacy_consent:
        raise HTTPException(status_code=422, detail="Privacy consent is required to save commuter preferences.")
    if not payload.phone_number and not payload.email:
        raise HTTPException(status_code=422, detail="Please enter a mobile number or email address.")

    phone_clean = (payload.phone_number or "").strip()
    email_clean = payload.email.strip() if payload.email and "@" in payload.email else None
    phone_key = phone_hash(phone_clean) if phone_clean else None
    email_key = email_hash(email_clean) if email_clean else None

    if find_account(db, phone_clean, email_clean):
        raise HTTPException(status_code=409, detail="You already have an account with these details. Please log in.")

    now_utc = datetime.now(timezone.utc)
    prof = reconnect_old_account(db, payload.full_name, email_clean) if email_clean else None
    if prof:
        prof.updated_at = now_utc   # their saved places and times stay as they were
    else:
        prof = CommuterProfile(
            user_uid=f"cp-{secrets.token_hex(6)}",
            full_name=payload.full_name,
            phone_hash=phone_key,
            phone_masked=_mask_phone(phone_clean) if phone_clean else None,
            email_hash=email_key,
            email_masked=masked_email(email_clean) if email_clean else None,
            preferred_language=payload.preferred_language,
            home_area=payload.home_area,
            work_area=payload.work_area,
            preferred_modes_json=json.dumps(payload.preferred_modes),
            morning_time=payload.morning_time,
            evening_time=payload.evening_time,
            whatsapp_opt_in=payload.whatsapp_opt_in,
            accessibility_pref=payload.accessibility_pref,
            privacy_consent=True,
            consent_ts=now_utc,
            updated_at=now_utc,
        )
        db.add(prof)
    prof.password_hash = hash_password(payload.password)
    prof.auth_mode = "password"

    # Sync WhatsApp opt-in safely with NotificationPreference if user opted in
    prefs = db.scalar(select(NotificationPreference))
    if prefs and payload.whatsapp_opt_in and phone_key:
        prefs.whatsapp_opt_in = True
        prefs.whatsapp_phone_hash = phone_key
        prefs.whatsapp_consent_ts = now_utc
    db.commit()
    db.refresh(prof)
    access_token = _create_auth_session(db, prof.user_uid)
    return {
        "signed_in": True,
        "auth_mode": prof.auth_mode,
        "access_token": access_token,
        "profile": _serialize_profile(prof),
    }


@router.get("/profile/{user_uid}")
def get_commuter_profile(user_uid: str, db: Session = Depends(get_db)):
    prof = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == user_uid))
    if prof is None:
        raise HTTPException(status_code=404, detail="Commuter profile not found")
    return _serialize_profile(prof)


@router.put("/profile/{user_uid}")
def update_commuter_profile(user_uid: str, payload: ProfileUpdateRequest, db: Session = Depends(get_db)):
    prof = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == user_uid))
    if prof is None:
        raise HTTPException(status_code=404, detail="Commuter profile not found")
    if payload.full_name is not None:
        prof.full_name = " ".join(payload.full_name.strip().split())
    if payload.preferred_language is not None:
        prof.preferred_language = payload.preferred_language
    if payload.home_area is not None:
        prof.home_area = payload.home_area.strip() or None
    if payload.work_area is not None:
        prof.work_area = payload.work_area.strip() or None
    if payload.preferred_modes is not None:
        prof.preferred_modes_json = json.dumps(payload.preferred_modes)
    if payload.morning_time is not None:
        prof.morning_time = payload.morning_time
    if payload.evening_time is not None:
        prof.evening_time = payload.evening_time
    if payload.whatsapp_opt_in is not None:
        prof.whatsapp_opt_in = payload.whatsapp_opt_in
    if payload.accessibility_pref is not None:
        prof.accessibility_pref = payload.accessibility_pref
    prof.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(prof)
    return _serialize_profile(prof)


@router.delete("/profile/{user_uid}")
def delete_commuter_profile(user_uid: str, db: Session = Depends(get_db)):
    prof = db.scalar(select(CommuterProfile).where(CommuterProfile.user_uid == user_uid))
    if prof is None:
        raise HTTPException(status_code=404, detail="Commuter profile not found")
    for sj in db.scalars(select(SavedJourneyRecord).where(SavedJourneyRecord.user_uid == user_uid)).all():
        db.delete(sj)
    for plan in db.scalars(select(EmailAlertPlan).where(EmailAlertPlan.user_uid == user_uid)).all():
        db.delete(plan)
    db.delete(prof)
    db.commit()
    return {"deleted": True, "user_uid": user_uid}


@router.get("/journeys/{user_uid}")
def list_saved_journeys(user_uid: str, db: Session = Depends(get_db)):
    rows = db.scalars(
        select(SavedJourneyRecord)
        .where(SavedJourneyRecord.user_uid == user_uid)
        .order_by(SavedJourneyRecord.is_favourite.desc(), SavedJourneyRecord.created_at.desc())
        .limit(30)
    ).all()
    return {
        "journeys": [
            {
                "id": r.id,
                "origin": r.origin,
                "destination": r.destination,
                "transport_mode": r.transport_mode,
                "departure_time": r.departure_time,
                "route_uid": r.route_uid,
                "route_code": r.route_code,
                "label": r.label,
                "is_favourite": r.is_favourite,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/journeys/{user_uid}", status_code=status.HTTP_201_CREATED)
def save_commuter_journey(user_uid: str, payload: SavedJourneyCreate, db: Session = Depends(get_db)):
    existing = db.scalar(
        select(SavedJourneyRecord).where(
            SavedJourneyRecord.user_uid == user_uid,
            SavedJourneyRecord.origin == payload.origin.strip(),
            SavedJourneyRecord.destination == payload.destination.strip(),
            SavedJourneyRecord.transport_mode == payload.transport_mode,
        )
    )
    if existing:
        existing.departure_time = payload.departure_time
        existing.route_uid = payload.route_uid or existing.route_uid
        existing.route_code = payload.route_code or existing.route_code
        if payload.is_favourite:
            existing.is_favourite = True
        if payload.label:
            existing.label = payload.label
        existing.created_at = datetime.now(timezone.utc)
        row = existing
    else:
        row = SavedJourneyRecord(
            user_uid=user_uid,
            origin=payload.origin.strip(),
            destination=payload.destination.strip(),
            transport_mode=payload.transport_mode,
            departure_time=payload.departure_time,
            route_uid=payload.route_uid,
            route_code=payload.route_code,
            label=payload.label,
            is_favourite=payload.is_favourite,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "origin": row.origin,
        "destination": row.destination,
        "transport_mode": row.transport_mode,
        "departure_time": row.departure_time,
        "route_uid": row.route_uid,
        "route_code": row.route_code,
        "label": row.label,
        "is_favourite": row.is_favourite,
        "created_at": row.created_at.isoformat(),
    }


@router.delete("/journeys/{user_uid}/{journey_id}")
def delete_saved_journey(user_uid: str, journey_id: int, db: Session = Depends(get_db)):
    row = db.scalar(
        select(SavedJourneyRecord).where(
            SavedJourneyRecord.id == journey_id,
            SavedJourneyRecord.user_uid == user_uid,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Saved journey not found")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": journey_id}


@router.post("/alerts/whatsapp-send-journey")
def send_journey_whatsapp(payload: WhatsAppJourneyNotifyRequest, db: Session = Depends(get_db)):
    """Dispatches the actual selected journey plan via configured WhatsApp provider without faking delivery."""
    settings = get_settings()
    prefs = db.scalar(select(NotificationPreference))
    crowd_txt = f"~{round(payload.estimated_crowd_pct)}% estimated crowd" if payload.estimated_crowd_pct is not None else "crowd estimate unavailable"
    summary_text = (
        f"[CommutePulse] {payload.origin} -> {payload.destination} ({payload.departure_time}): "
        f"{payload.service_label}, {crowd_txt}."
        + (f" Alternative: {payload.alternative_label}." if payload.alternative_label else "")
    )
    if not settings.whatsapp_configured:
        return {
            "delivery_state": "Not Configured",
            "delivered": False,
            "summary_text": summary_text,
            "detail": "WhatsApp Cloud API / Twilio credentials are not configured in .env. Share the journey summary manually instead.",
        }
    if not prefs or not prefs.whatsapp_opt_in:
        return {
            "delivery_state": "Awaiting Consent",
            "delivered": False,
            "summary_text": summary_text,
            "detail": "Explicit WhatsApp opt-in consent is required before sending notifications.",
        }
    if not payload.phone_number.strip():
        return {
            "delivery_state": "Failed",
            "delivered": False,
            "summary_text": summary_text,
            "detail": "Enter your opted-in WhatsApp number in Alerts to dispatch.",
        }
    phone = _normalize_whatsapp_phone(payload.phone_number)
    phone_hash = WhatsAppNotifier.hash_phone(phone)
    if prefs.whatsapp_verified_at is None or prefs.whatsapp_phone_hash != phone_hash:
        return {
            "delivery_state": "Awaiting Verification",
            "delivered": False,
            "summary_text": summary_text,
            "detail": "The WhatsApp number must be verified and match the stored consented number.",
        }
    dedupe_key = hashlib.sha256(
        f"{phone_hash}|{payload.origin}|{payload.destination}|{payload.departure_time}|{payload.service_label}|{datetime.now(timezone.utc).strftime('%Y-%m-%d')}".encode()
    ).hexdigest()
    existing_delivery = db.scalar(select(WhatsAppDelivery).where(WhatsAppDelivery.dedupe_key == dedupe_key))
    if existing_delivery:
        return {
            "delivery_state": "Duplicate Prevented",
            "delivered": False,
            "provider_message_id": existing_delivery.provider_message_id,
            "summary_text": summary_text,
            "detail": "This journey notification was already dispatched for today.",
        }
    res = WhatsAppNotifier.send_pre_trip_nudge(
        prefs,
        phone_number=phone,
        trip_label=f"{payload.departure_time} {payload.origin} -> {payload.destination}",
        level=crowd_txt,
        alternative=payload.alternative_label or payload.service_label,
        occupancy_delta=0.2,
        inside_lock_window=False,
        severe_event=False,
    )
    db.add(WhatsAppDelivery(
        dedupe_key=dedupe_key,
        phone_hash=phone_hash,
        provider=settings.whatsapp_provider,
        provider_message_id=res.get("provider_message_id"),
        status=res.get("status", "Unknown"),
        detail=res.get("detail"),
    ))
    db.commit()
    return {
        "delivery_state": "Sent" if res.get("delivered") else "Failed",
        "delivered": bool(res.get("delivered")),
        "provider_message_id": res.get("provider_message_id"),
        "summary_text": summary_text,
        "detail": res.get("detail"),
    }
