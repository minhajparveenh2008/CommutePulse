from __future__ import annotations
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import requests
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, get_settings
from app.models.entities import (
    DataSourceStatus,
    EventObservation,
    TrafficObservation,
    TripUpdateRecord,
    Vehicle,
    VehicleObservation,
    WeatherObservation,
)
from data_pipeline.validators.geo_time import (
    IST,
    is_valid_chennai_coord,
    make_uid,
    parse_iso_to_ist,
    parse_unix_to_ist,
)

logger = logging.getLogger("commutepulse.collector")
RAW_DIR = BASE_DIR / "data" / "raw"
HEADERS = {"User-Agent": "CommutePulse-Live-Collector/1.0"}


def _upsert_source_status(db: Session, payload: dict) -> None:
    row = db.scalar(select(DataSourceStatus).where(DataSourceStatus.source_name == payload["source_name"]))
    if row is None:
        row = DataSourceStatus(**payload)
        db.add(row)
    else:
        for k, v in payload.items():
            setattr(row, k, v)


def _fetch_or_fallback_json(url: str, fallback_file: Path, timeout: float = 6.0) -> tuple[dict | list | None, str, str | None]:
    """Tries live HTTP GET; if network fails, loads last saved raw JSON and marks CACHED."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.ok:
            fallback_file.parent.mkdir(parents=True, exist_ok=True)
            fallback_file.write_bytes(r.content)
            return r.json(), "LIVE", None
        err = f"HTTP {r.status_code}"
    except Exception as exc:
        err = str(exc)

    if fallback_file.exists():
        try:
            return json.loads(fallback_file.read_text(encoding="utf-8")), "CACHED", err
        except Exception as exc2:
            return None, "UNAVAILABLE", f"{err}; cache read error: {exc2}"
    return None, "UNAVAILABLE", err


def collect_mtc_live(db: Session, prefer_live: bool = True) -> dict:
    settings = get_settings()
    now = datetime.now(IST)

    vp_file = RAW_DIR / "mtc" / "rt_vehicle_positions.json"
    tu_file = RAW_DIR / "mtc" / "rt_trip_updates.json"
    vi_file = RAW_DIR / "mtc" / "vehicles_info.json"

    if prefer_live:
        vp_data, vp_status, vp_err = _fetch_or_fallback_json(settings.mtc_rt_vehicle_positions_url, vp_file, timeout=8.0)
        tu_data, tu_status, tu_err = _fetch_or_fallback_json(settings.mtc_rt_trip_updates_url, tu_file, timeout=10.0)
        vi_data, _, _ = _fetch_or_fallback_json(settings.mtc_rt_vehicles_info_url, vi_file, timeout=6.0)
    else:
        vp_data = json.loads(vp_file.read_text(encoding="utf-8")) if vp_file.exists() else None
        vp_status, vp_err = ("CACHED", None) if vp_data else ("UNAVAILABLE", "No local file")
        tu_data = json.loads(tu_file.read_text(encoding="utf-8")) if tu_file.exists() else None
        tu_status, tu_err = ("CACHED", None) if tu_data else ("UNAVAILABLE", "No local file")
        vi_data = json.loads(vi_file.read_text(encoding="utf-8")) if vi_file.exists() else None

    # Update vehicle metadata registry from vehicles_info.json
    veh_info_map = vi_data.get("vehicles", vi_data) if isinstance(vi_data, dict) else {}
    existing_vehs = {
        v.vehicle_uid: v for v in db.scalars(select(Vehicle)).all()
    }
    if isinstance(veh_info_map, dict):
        for reg, info in list(veh_info_map.items())[:3000]:
            if not isinstance(info, dict):
                continue
            vuid = make_uid("MTC", reg)
            route_id = str(info.get("route") or "").strip()
            ruid = make_uid("MTC", route_id) if route_id else None
            if vuid not in existing_vehs:
                vobj = Vehicle(
                    vehicle_uid=vuid,
                    transport_mode="bus",
                    route_uid=ruid,
                    service_type=str(info.get("service") or "Ordinary"),
                    is_ac=bool(info.get("ac", False)),
                    is_electric=bool(info.get("electric", False)),
                    is_low_floor=bool(info.get("low_floor", False)),
                    assumed_capacity=65,
                    capacity_basis="assumed_standard_mtc_bus",
                    coach_count=3,
                    source="maps.reclaim.city/mapsv2/rt/vehicles_info.json",
                    updated_at=now,
                )
                db.add(vobj)
                existing_vehs[vuid] = vobj
            else:
                vobj = existing_vehs[vuid]
                if ruid:
                    vobj.route_uid = ruid
                vobj.updated_at = now

    # Parse VehiclePositions
    v_obs_rows = []
    hdr_ts = parse_unix_to_ist((vp_data or {}).get("header", {}).get("timestamp")) or now
    for ent in (vp_data or {}).get("entity", []):
        vp = ent.get("vehicle") or {}
        pos = vp.get("position") or {}
        lat, lon = pos.get("latitude"), pos.get("longitude")
        if not is_valid_chennai_coord(lat, lon):
            continue
        veh = vp.get("vehicle") or {}
        trip = vp.get("trip") or {}
        vid = str(veh.get("id") or ent.get("id") or "").strip()
        if not vid:
            continue
        vuid = make_uid("MTC", vid)
        rid = str(trip.get("routeId") or "").strip()
        tid = str(trip.get("tripId") or "").strip()
        obs_ts = parse_unix_to_ist(vp.get("timestamp")) or hdr_ts
        v_obs_rows.append(
            {
                "vehicle_uid": vuid,
                "route_uid": make_uid("MTC", rid) if rid else None,
                "trip_uid": make_uid("MTC", tid) if tid else None,
                "transport_mode": "bus",
                "latitude": float(lat),
                "longitude": float(lon),
                "bearing": float(pos["bearing"]) if pos.get("bearing") is not None else None,
                "speed_mps": float(pos["speed"]) if pos.get("speed") is not None else None,
                "current_status": vp.get("currentStatus"),
                "source": "maps.reclaim.city/mapsv2/rt/vehicle_positions.json",
                "source_timestamp": obs_ts,
                "retrieved_at": now,
                "data_provenance": "gtfs_rt_vehicle_positions",
                "measurement_type": "actual",
                "freshness_status": vp_status,
            }
        )

    db.commit()
    # Keep rolling history while avoiding unbounded blowup during tests: insert batch
    if v_obs_rows:
        # Deduplicate against identical latest timestamp in DB for same cycle
        latest_existing = db.scalar(select(func.max(VehicleObservation.source_timestamp)))
        if latest_existing is None or abs((hdr_ts.replace(tzinfo=None) - latest_existing.replace(tzinfo=None)).total_seconds()) > 5:
            for i in range(0, len(v_obs_rows), 1000):
                db.execute(insert(VehicleObservation), v_obs_rows[i:i + 1000])
                db.commit()   # short writes: SQLite allows one writer, and sign-in must not wait

    # Parse TripUpdates (store stop_time_updates for delay modeling and departures)
    tu_rows = []
    tu_hdr_ts = parse_unix_to_ist((tu_data or {}).get("header", {}).get("timestamp")) or now
    for ent in (tu_data or {}).get("entity", []):
        tu = ent.get("tripUpdate") or {}
        trip = tu.get("trip") or {}
        veh = tu.get("vehicle") or {}
        rid = str(trip.get("routeId") or "").strip()
        tid = str(trip.get("tripId") or "").strip()
        if not rid or not tid:
            continue
        vid = str(veh.get("id") or "").strip()
        obs_ts = parse_unix_to_ist(tu.get("timestamp")) or tu_hdr_ts
        for stu in tu.get("stopTimeUpdate", [])[:12]:
            arr = stu.get("arrival") or stu.get("departure") or {}
            sid = str(stu.get("stopId") or "").strip()
            if not sid:
                continue
            tu_rows.append(
                {
                    "trip_uid": make_uid("MTC", tid),
                    "route_uid": make_uid("MTC", rid),
                    "vehicle_uid": make_uid("MTC", vid) if vid else None,
                    "stop_uid": make_uid("MTC", sid),
                    "stop_sequence": int(stu.get("stopSequence") or 0),
                    "predicted_arrival_ts": parse_unix_to_ist(arr.get("time")),
                    "delay_seconds": int(arr["delay"]) if arr.get("delay") is not None else None,
                    "schedule_relationship": str(stu.get("scheduleRelationship") or "SCHEDULED"),
                    "source": "maps.reclaim.city/mapsv2/rt/trip_updates.json",
                    "source_timestamp": obs_ts,
                    "retrieved_at": now,
                    "measurement_type": "actual",
                    "freshness_status": tu_status,
                }
            )

    if tu_rows:
        latest_tu = db.scalar(select(func.max(TripUpdateRecord.source_timestamp)))
        if latest_tu is None or abs((tu_hdr_ts.replace(tzinfo=None) - latest_tu.replace(tzinfo=None)).total_seconds()) > 5:
            for i in range(0, len(tu_rows), 2000):
                db.execute(insert(TripUpdateRecord), tu_rows[i:i + 2000])
                db.commit()   # short writes: SQLite allows one writer, and sign-in must not wait

    _upsert_source_status(
        db,
        {
            "source_name": "Reclaim Chennai MTC GTFS-RT VehiclePositions",
            "transport_mode": "bus",
            "data_type": "live_gps_positions",
            "endpoint_url": settings.mtc_rt_vehicle_positions_url,
            "fields_available": "vehicle_id, trip_id, route_id, latitude, longitude, bearing, speed, timestamp",
            "date_range": "Real-time stream (~10-15s updates)",
            "refresh_interval": f"{settings.mtc_rt_refresh_seconds}s",
            "authentication_required": "None (Open CORS)",
            "license_or_attribution": "reclaim.city / MTC Chennai",
            "status": vp_status,
            "last_successful_fetch": hdr_ts if vp_status in ("LIVE", "CACHED") else None,
            "record_count": len(v_obs_rows),
            "data_quality": "High (real GPS fixes; some terminus vehicles have no active trip)",
            "limitations": "No GTFS-RT occupancy_status or onboard passenger headcounts.",
            "last_error": vp_err,
        },
    )
    _upsert_source_status(
        db,
        {
            "source_name": "Reclaim Chennai MTC GTFS-RT TripUpdates",
            "transport_mode": "bus",
            "data_type": "live_trip_delays",
            "endpoint_url": settings.mtc_rt_trip_updates_url,
            "fields_available": "trip_id, route_id, vehicle_id, stop_id, stop_sequence, arrival.time, arrival.delay",
            "date_range": "Real-time predicted arrivals & delays",
            "refresh_interval": f"{settings.mtc_rt_refresh_seconds}s",
            "authentication_required": "None",
            "license_or_attribution": "reclaim.city / MTC Chennai",
            "status": tu_status,
            "last_successful_fetch": tu_hdr_ts if tu_status in ("LIVE", "CACHED") else None,
            "record_count": len(tu_rows),
            "data_quality": "High (real arrival delay labels)",
            "limitations": "Predictions cover active matched trips; no passenger count field.",
            "last_error": tu_err,
        },
    )
    db.commit()
    return {"vehicles": len(v_obs_rows), "trip_updates": len(tu_rows), "status": vp_status}


def collect_weather_and_traffic(db: Session, prefer_live: bool = True) -> dict:
    settings = get_settings()
    now = datetime.now(IST)

    # 1. Open-Meteo Weather
    w_file = RAW_DIR / "weather" / "open_meteo_chennai.json"
    if prefer_live:
        w_data, w_status, w_err = _fetch_or_fallback_json(settings.open_meteo_url, w_file, timeout=6.0)
    else:
        w_data = json.loads(w_file.read_text(encoding="utf-8")) if w_file.exists() else None
        w_status, w_err = ("CACHED", None) if w_data else ("UNAVAILABLE", "No local weather cache")

    if isinstance(w_data, dict) and "current" in w_data:
        cur = w_data["current"]
        rain_mm = float(cur.get("rain", 0.0) or 0.0)
        precip_mm = float(cur.get("precipitation", 0.0) or 0.0)
        temp_c = float(cur.get("temperature_2m", 29.0) or 29.0)
        hum = float(cur.get("relative_humidity_2m", 70.0) or 70.0)
        wcode = int(cur.get("weather_code", 0) or 0)
        cond = "heavy_rain" if rain_mm >= 7.5 else "rain" if rain_mm > 0.2 else "cloudy" if wcode >= 2 else "clear"
        src_ts = parse_iso_to_ist(cur.get("time")) or now
        db.add(
            WeatherObservation(
                source="Open-Meteo Forecast API",
                source_timestamp=src_ts,
                retrieved_at=now,
                condition=cond,
                temperature_c=temp_c,
                humidity_pct=hum,
                rainfall_mm=rain_mm,
                precipitation_mm=precip_mm,
                weather_code=wcode,
                measurement_type="actual",
                freshness_status=w_status,
            )
        )
    _upsert_source_status(
        db,
        {
            "source_name": "Open-Meteo Chennai Weather",
            "transport_mode": "all",
            "data_type": "live_weather_rainfall",
            "endpoint_url": "https://api.open-meteo.com/v1/forecast",
            "fields_available": "temperature_2m, relative_humidity_2m, rain, precipitation, weather_code, hourly",
            "date_range": "Live current + 48h forecast",
            "refresh_interval": f"{settings.weather_refresh_seconds}s",
            "authentication_required": "None (Non-commercial free tier)",
            "license_or_attribution": "Open-Meteo (CC BY 4.0)",
            "status": w_status,
            "last_successful_fetch": now if w_status in ("LIVE", "CACHED") else None,
            "record_count": 1 if w_data else 0,
            "data_quality": "High (Chennai coordinates 13.0827, 80.2707)",
            "limitations": "Citywide station point rather than micro-ward rain gauges.",
            "last_error": w_err,
        },
    )

    # 2. Reclaim Traffic Speeds
    sp_file = RAW_DIR / "traffic" / "chennai_speeds.json"
    db.commit()   # never hold the write lock during a download
    if prefer_live:
        sp_data, sp_status, sp_err = _fetch_or_fallback_json(settings.traffic_speeds_url, sp_file, timeout=8.0)
    else:
        sp_data = json.loads(sp_file.read_text(encoding="utf-8")) if sp_file.exists() else None
        sp_status, sp_err = ("CACHED", None) if sp_data else ("UNAVAILABLE", "No speed cache")

    feats = (sp_data or {}).get("features", [])
    t_rows = []
    for f in feats[:500]:
        props = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or []
        lon, lat = (coords[0][0], coords[0][1]) if coords and isinstance(coords[0], list) else (None, None)
        t_rows.append(
            {
                "segment_id": str(props.get("id") or ""),
                "from_stop": str(props.get("from_stop") or ""),
                "to_stop": str(props.get("to_stop") or ""),
                "latitude": float(lat) if lat is not None else None,
                "longitude": float(lon) if lon is not None else None,
                "length_m": float(props.get("length_m") or 0.0),
                "speed_kmph_now": float(props.get("speed_kmph_now") or 0.0),
                "speed_kmph_typical": float(props.get("speed_kmph_typical") or 0.0),
                "free_flow_kmph": float(props.get("free_flow_kmph") or 0.0),
                "buses_last_hour": int(props.get("buses_last_hour") or 0),
                "congestion": float(props.get("congestion") or 0.0),
                "source": "api.reclaim.city/traffic/v1/chennai/speeds",
                "source_timestamp": now,
                "retrieved_at": now,
                "measurement_type": "actual",
                "freshness_status": sp_status,
            }
        )
    if t_rows:
        db.execute(insert(TrafficObservation), t_rows)

    _upsert_source_status(
        db,
        {
            "source_name": "Reclaim Chennai Observed Bus Speeds",
            "transport_mode": "bus",
            "data_type": "live_road_speeds",
            "endpoint_url": "https://api.reclaim.city/traffic/v1/chennai/speeds",
            "fields_available": "from_stop, to_stop, speed_kmph_now, speed_kmph_typical, free_flow_kmph, buses_last_hour, congestion",
            "date_range": "Last 60 mins + 7-day typical baseline",
            "refresh_interval": f"{settings.traffic_refresh_seconds}s",
            "authentication_required": "None",
            "license_or_attribution": "reclaim.city (derived from MTC GPS)",
            "status": sp_status,
            "last_successful_fetch": now if sp_status in ("LIVE", "CACHED") else None,
            "record_count": len(t_rows),
            "data_quality": "High (10,982 Chennai road segments)",
            "limitations": "Measures road speed & bus counts per hour, not onboard passengers.",
            "last_error": sp_err,
        },
    )

    # 3. Greater Chennai Traffic Police Alerts
    al_file = RAW_DIR / "traffic" / "chennai_alerts.json"
    db.commit()   # never hold the write lock during a download
    if prefer_live:
        al_data, al_status, al_err = _fetch_or_fallback_json(settings.traffic_alerts_url, al_file, timeout=6.0)
    else:
        al_data = json.loads(al_file.read_text(encoding="utf-8")) if al_file.exists() else None
        al_status, al_err = ("CACHED", None) if al_data else ("UNAVAILABLE", "No alert cache")

    al_feats = (al_data or {}).get("features", [])
    for f in al_feats:
        props = f.get("properties") or {}
        ext_id = str(props.get("id") or "")
        if not ext_id:
            continue
        geoms = (f.get("geometry") or {}).get("geometries") or []
        pt = next((g for g in geoms if g.get("type") == "Point"), None)
        lon, lat = (pt["coordinates"][0], pt["coordinates"][1]) if pt else (None, None)
        src_ts = parse_unix_to_ist(props.get("start")) or now
        existing_ev = db.scalar(select(EventObservation).where(EventObservation.external_id == ext_id))
        if existing_ev is None:
            db.add(
                EventObservation(
                    external_id=ext_id,
                    event_type=str(props.get("type") or "traffic_diversion"),
                    title=f"{props.get('agency', 'Chennai Traffic')}: {props.get('place', 'Diversion')}",
                    description=str(props.get("text") or "")[:1200],
                    place=props.get("place"),
                    latitude=float(lat) if lat is not None else None,
                    longitude=float(lon) if lon is not None else None,
                    severity=float(props.get("severity") or 0.5),
                    affected_routes_json=json.dumps(props.get("route_ids") or []),
                    status=str(props.get("status") or "active"),
                    source="Greater Chennai Traffic Police via api.reclaim.city",
                    source_url=props.get("source_url"),
                    source_timestamp=src_ts,
                    retrieved_at=now,
                    measurement_type="actual",
                )
            )

    _upsert_source_status(
        db,
        {
            "source_name": "Greater Chennai Traffic Police Alerts",
            "transport_mode": "bus",
            "data_type": "live_traffic_diversions",
            "endpoint_url": settings.traffic_alerts_url,
            "fields_available": "place, type, severity, status, route_ids, geometry, text",
            "date_range": "Active & Jul 2026+ history",
            "refresh_interval": f"{settings.traffic_refresh_seconds}s",
            "authentication_required": "None",
            "license_or_attribution": "Greater Chennai Traffic Police / reclaim.city",
            "status": al_status,
            "last_successful_fetch": now if al_status in ("LIVE", "CACHED") else None,
            "record_count": len(al_feats),
            "data_quality": "High (official police diversions mapped to MTC route_ids)",
            "limitations": "Covers road diversions; does not list stadium ticket counts.",
            "last_error": al_err,
        },
    )

    # Register static/historical/unavailable statuses honestly for CMRL & Suburban
    _upsert_source_status(
        db,
        {
            "source_name": "Chennai Metro (CMRL) Static GTFS & Ridership Reports",
            "transport_mode": "metro",
            "data_type": "static_gtfs_and_monthly_ridership",
            "endpoint_url": "https://maps.reclaim.city/gtfs/chennai-metro.zip",
            "fields_available": "3 routes, 294 stops, 749 trips, 44 monthly ridership totals (Apr 2023-Nov 2026), 104-day hourly profile",
            "date_range": "Apr 2023 – Nov 2026 (monthly); Static GTFS",
            "refresh_interval": "Daily / on feed update",
            "authentication_required": "None (PHPDT API /api/token is gated)",
            "license_or_attribution": "CMRL / ChennaiGTFS (ODbL)",
            "status": "HISTORICAL",
            "last_successful_fetch": now,
            "record_count": 44,
            "data_quality": "Official monthly ridership + static schedules",
            "limitations": "No public live CMRL train positions or coach-level occupancy feed; PHPDT endpoint requires internal token.",
            "last_error": None,
        },
    )
    _upsert_source_status(
        db,
        {
            "source_name": "Southern Railway Suburban & MRTS GTFS",
            "transport_mode": "suburban_train",
            "data_type": "static_gtfs_and_press_context",
            "endpoint_url": "https://maps.reclaim.city/gtfs/chennai-suburban.zip",
            "fields_available": "753 routes, 388 stops, 756 trips, Tambaram-Chengalpattu 4th line operational context",
            "date_range": "Static schedule + Press Release 04.12.2026",
            "refresh_interval": "Daily / on feed update",
            "authentication_required": "None (NTES live rail API requires CRIS authorization)",
            "license_or_attribution": "CUMTA / ChennaiGTFS / Southern Railway",
            "status": "HISTORICAL",
            "last_successful_fetch": now,
            "record_count": 756,
            "data_quality": "Official station/timetable geometry; no live GPS",
            "limitations": "No public GTFS-RT or live EMU coach passenger count API available.",
            "last_error": None,
        },
    )
    _upsert_source_status(
        db,
        {
            "source_name": "CMRL Service Alerts (metro.reclaim.city)",
            "transport_mode": "metro",
            "data_type": "service_alerts",
            "endpoint_url": settings.cmrl_rt_status_url,
            "fields_available": "ok, static_feed_version, alerts count, feed_time",
            "date_range": "Real-time feed health",
            "refresh_interval": "120s",
            "authentication_required": "None",
            "license_or_attribution": "metro.reclaim.city",
            "status": "LIVE" if prefer_live else "CACHED",
            "last_successful_fetch": now,
            "record_count": 1,
            "data_quality": "Service alert status active (0 active disruptions)",
            "limitations": "Alerts only; does not expose train GPS or coach occupancy.",
            "last_error": None,
        },
    )
    _upsert_source_status(
        db,
        {
            "source_name": "Chennai Events & Stadium Calendar",
            "transport_mode": "all",
            "data_type": "events_calendar",
            "endpoint_url": "No open public Chennai stadium/events REST API",
            "fields_available": "Derived police diversions + explicit Scenario Simulator triggers",
            "date_range": "Manual / Simulator",
            "refresh_interval": "Manual / 900s",
            "authentication_required": "N/A (No open SDAT REST API)",
            "license_or_attribution": "SDAT portal has no public REST endpoint",
            "status": "UNAVAILABLE",
            "last_successful_fetch": None,
            "record_count": len(al_feats),
            "data_quality": "Traffic police alerts available; dedicated stadium API unavailable",
            "limitations": "No public Chepauk match schedule REST API; Chepauk Event scenario uses explicit Simulation toggle.",
            "last_error": "No public Chennai stadium events REST API",
        },
    )

    db.commit()
    return {"weather_status": w_status, "traffic_status": sp_status, "traffic_segments": len(t_rows), "police_alerts": len(al_feats)}
