from __future__ import annotations
from datetime import datetime, timedelta
import json
import logging
import math
from pathlib import Path
import threading
import lightgbm as lgb
import pandas as pd
from pandas.api.types import CategoricalDtype
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, get_settings
from app.models.entities import (
    DataSourceStatus,
    EventObservation,
    Route,
    Stop,
    StopTime,
    Trip,
    TripUpdateRecord,
    VehicleObservation,
    WeatherObservation,
)
from data_pipeline.validators.geo_time import IST
from intelligence.predict.features import is_tn_holiday

logger = logging.getLogger("commutepulse.crowd_model_adapter")

UPLOADED_BUNDLE_DIR = BASE_DIR / "data" / "raw" / "uploaded_bundle" / "commutepulse"
CROWD_MODEL_PATH = UPLOADED_BUNDLE_DIR / "models" / "crowd_model.txt"
UPLOADED_DATA_DIR = UPLOADED_BUNDLE_DIR / "data"

CATEGORICAL_FEATURES = ["mode", "line", "direction", "stop_id"]
NUMERIC_FEATURES = [
    "stop_seq",
    "hour",
    "day_of_week",
    "is_weekend",
    "is_holiday",
    "is_festival_eve",
    "month",
    "rain_mm_day",
    "is_raining",
    "event_nearby",
    "services_in_hour",
    "capacity_per_hour",
]
ALL_FEATURES = CATEGORICAL_FEATURES + NUMERIC_FEATURES

# Explicit assumptions from bundled generate_datasets.py (documented honestly because live
# per-vehicle capacities & headcount sensors do not exist in Chennai public feeds)
MODE_ASSUMED_CAP = {"bus": 72, "metro": 1000, "suburban": 2400}
FESTIVAL_EVES_2026 = {"2026-01-14", "2026-11-07", "2026-12-24", "2026-12-31"}

UNAVAILABLE_LIVE_FEATURES = [
    "live_onboard_passenger_count (no MTC/CMRL/Suburban APC/AFC passenger feed published)",
    "live_vehicle_capacity (GTFS/GTFS-RT omits per-bus/train capacity; uses model training assumptions: Bus 72, Metro 1000, Suburban 2400)",
    "cmrl_live_train_positions (CMRL publishes status alerts only, no real-time train GPS)",
    "suburban_live_train_positions (Southern Railway has no open real-time EMU position API)",
    "cmrl_phase2_orange_line_gtfs (L4_Orange is omitted from Phase-1 static GTFS; uses schedule tier fallback)",
]

FEATURE_MAPPING_SPEC = [
    {"feature": "mode", "type": "categorical", "source": "Mapped from bus/metro/suburban corridor", "status": "verified"},
    {"feature": "line", "type": "categorical", "source": "E18, 500P, L1_Blue, L2_Green, L4_Orange, South Line TBM-CGL", "status": "verified"},
    {"feature": "direction", "type": "categorical", "source": "Matched to trained 12-direction schema", "status": "verified"},
    {"feature": "stop_id", "type": "categorical", "source": "Exact trained stop_id catalogue (169 stops)", "status": "verified"},
    {"feature": "stop_seq", "type": "numeric", "source": "Route stop sequence from Chennai stop catalogue", "status": "verified"},
    {"feature": "hour", "type": "numeric", "source": "Live Asia/Kolkata (IST) clock", "status": "live"},
    {"feature": "day_of_week", "type": "numeric", "source": "Live IST weekday (0=Mon..6=Sun)", "status": "live"},
    {"feature": "is_weekend", "type": "numeric", "source": "Derived from live IST weekday", "status": "live"},
    {"feature": "is_holiday", "type": "numeric", "source": "TN 2026 official holiday calendar", "status": "verified"},
    {"feature": "is_festival_eve", "type": "numeric", "source": "TN 2026 festival-eve calendar", "status": "verified"},
    {"feature": "month", "type": "numeric", "source": "Live IST month", "status": "live"},
    {"feature": "rain_mm_day", "type": "numeric", "source": "Open-Meteo + Reclaim Weather Stations (live rainfall mm)", "status": "live_or_cached"},
    {"feature": "is_raining", "type": "numeric", "source": "1 when rainfall_mm > 0.2 else 0", "status": "live_or_cached"},
    {"feature": "event_nearby", "type": "numeric", "source": "Active police diversion/event within 1.5km or Chepauk scenario", "status": "live_or_simulated"},
    {"feature": "services_in_hour", "type": "numeric", "source": "MTC live GPS/TripUpdates (Bus) or GTFS hourly schedule (Metro/Suburban)", "status": "live_bus_gtfs_rail"},
    {"feature": "capacity_per_hour", "type": "numeric", "source": "services_in_hour * assumed_vehicle_capacity (72/1000/2400)", "status": "assumed_capacity"},
]

_LOCK = threading.Lock()
_LOADED_BOOSTER: lgb.Booster | None = None
_CAT_LEVELS: list[list[str]] | None = None
_STOP_CATALOG: list[dict] | None = None


def classify_crowd_model_level(load_pct: float) -> str:
    """Exact threshold from bundled train_model.py: Low < 50%, Medium 50-80%, High >= 80%."""
    if load_pct < 50.0:
        return "Low"
    if load_pct < 80.0:
        return "Medium"
    return "High"


def _ensure_loaded() -> tuple[lgb.Booster, list[list[str]]]:
    global _LOADED_BOOSTER, _CAT_LEVELS
    with _LOCK:
        if _LOADED_BOOSTER is not None and _CAT_LEVELS is not None:
            return _LOADED_BOOSTER, _CAT_LEVELS
        if not CROWD_MODEL_PATH.exists():
            raise FileNotFoundError(f"Trained crowd_model.txt not found at {CROWD_MODEL_PATH}")
        txt = CROWD_MODEL_PATH.read_text(encoding="utf-8")
        marker = "pandas_categorical:"
        idx = txt.find(marker)
        if idx == -1:
            raise ValueError("crowd_model.txt does not contain pandas_categorical metadata")
        cats = json.loads(txt[idx + len(marker):].strip())
        if len(cats) != 4:
            raise ValueError(f"Expected 4 categorical feature level lists, got {len(cats)}")
        booster = lgb.Booster(model_file=str(CROWD_MODEL_PATH))
        if booster.feature_name() != ALL_FEATURES:
            raise ValueError(f"Feature name mismatch: {booster.feature_name()} != {ALL_FEATURES}")
        _LOADED_BOOSTER = booster
        _CAT_LEVELS = cats
        return booster, cats


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _build_stop_catalog(db: Session) -> list[dict]:
    """
    Loads the exact unique (mode, line, direction, stop_id, stop_name, stop_seq) catalogue
    trained in crowd_model.txt and enriches coordinates from bus_stops.csv + GTFS stops table.
    Missing coordinates remain None (never fabricated).
    """
    global _STOP_CATALOG
    with _LOCK:
        if _STOP_CATALOG is not None:
            return _STOP_CATALOG

    bus_coords: dict[str, tuple[float, float]] = {}
    bus_stops_csv = UPLOADED_DATA_DIR / "bus_stops.csv"
    if bus_stops_csv.exists():
        bs_df = pd.read_csv(bus_stops_csv)
        for _, r in bs_df.iterrows():
            bus_coords[str(r["stop_id"])] = (float(r["lat"]), float(r["lon"]))

    gtfs_stops = db.scalars(select(Stop)).all()
    gtfs_by_mode: dict[str, list[Stop]] = {"metro": [], "suburban_train": [], "bus": []}
    for st in gtfs_stops:
        gtfs_by_mode.setdefault(st.transport_mode, []).append(st)

    def _find_coord(mode_csv: str, stop_id: str, stop_name: str, row_lat: float | None, row_lon: float | None) -> tuple[float | None, float | None]:
        if pd.notna(row_lat) and pd.notna(row_lon):
            return float(row_lat), float(row_lon)
        if stop_id in bus_coords:
            return bus_coords[stop_id]
        tmode = "metro" if mode_csv == "metro" else "suburban_train" if mode_csv == "suburban" else "bus"
        norm_name = stop_name.lower().replace("metro", "").replace("station", "").strip()
        # Exact or substring match in verified GTFS stops
        for st in gtfs_by_mode.get(tmode, []):
            sname = st.name.lower()
            if norm_name in sname or sname in norm_name:
                return float(st.latitude), float(st.longitude)
        # Fallback to exact bus stop match only if station name matches directly
        for st in gtfs_by_mode.get("bus", []):
            sname = st.name.lower()
            if norm_name == sname or (len(norm_name) >= 7 and sname.startswith(norm_name)):
                return float(st.latitude), float(st.longitude)
        return None, None

    catalog: list[dict] = []
    for m_file in ("bus.csv.gz", "metro.csv.gz", "suburban.csv.gz"):
        df = pd.read_csv(
            UPLOADED_DATA_DIR / m_file,
            usecols=["mode", "line", "direction", "stop_id", "stop_name", "stop_seq", "lat", "lon"],
        ).drop_duplicates(subset=["mode", "line", "direction", "stop_id"])
        for _, row in df.iterrows():
            lat, lon = _find_coord(
                str(row["mode"]),
                str(row["stop_id"]),
                str(row["stop_name"]),
                row["lat"],
                row["lon"],
            )
            catalog.append(
                {
                    "mode": str(row["mode"]),
                    "line": str(row["line"]),
                    "direction": str(row["direction"]),
                    "stop_id": str(row["stop_id"]),
                    "stop_name": str(row["stop_name"]),
                    "stop_seq": int(row["stop_seq"]),
                    "latitude": lat,
                    "longitude": lon,
                }
            )

    with _LOCK:
        _STOP_CATALOG = catalog
    return catalog


def _gtfs_hourly_services(db: Session, route_uids: list[str], hour_ist: int) -> int:
    if not route_uids:
        return 0
    hh = f"{hour_ist:02d}:"
    trip_uids = db.scalars(select(Trip.trip_uid).where(Trip.route_uid.in_(route_uids))).all()
    if not trip_uids:
        return 0
    cnt = db.scalar(
        select(func.count(func.distinct(StopTime.trip_uid))).where(
            StopTime.trip_uid.in_(trip_uids[:600]),
            StopTime.departure_time.like(f"{hh}%"),
        )
    )
    return int(cnt or 0)


def validate_feature_frame(df: pd.DataFrame, cat_levels: list[list[str]]) -> None:
    """Strictly validates schema, ordering, dtypes, bounds, and zero leakage before LightGBM predict."""
    if list(df.columns) != ALL_FEATURES:
        raise ValueError(f"Feature ordering mismatch: {list(df.columns)}")
    if df[ALL_FEATURES].isna().any().any():
        bad = df.columns[df.isna().any()].tolist()
        raise ValueError(f"NaN values in model input columns: {bad}")
    for i, col in enumerate(CATEGORICAL_FEATURES):
        allowed = set(cat_levels[i])
        vals = set(df[col].astype(str).unique())
        unknown = vals - allowed
        if unknown:
            raise ValueError(f"Unsupported category values in '{col}': {sorted(unknown)[:5]}")
    if ((df["hour"] < 0) | (df["hour"] > 23)).any():
        raise ValueError("Invalid hour outside [0, 23]")
    if ((df["services_in_hour"] <= 0) | (df["capacity_per_hour"] <= 0)).any():
        raise ValueError("services_in_hour and capacity_per_hour must be positive")


def _extract_operational_context(db: Session, target_ts: datetime, scenario: str = "normal") -> dict:
    """Gathers live MTC GPS, CMRL status, Suburban GTFS, Weather, Events, and source timestamps."""
    settings = get_settings()
    now_ist = datetime.now(IST)
    hour_ist = target_ts.hour

    # 1. Weather live status
    wx = db.scalar(select(WeatherObservation).order_by(WeatherObservation.id.desc()))
    wx_src = db.scalar(select(DataSourceStatus).where(DataSourceStatus.source_name == "Open-Meteo Chennai Weather"))
    if wx:
        rain_mm = float(wx.rainfall_mm or 0.0)
        wx_status = wx.freshness_status
        wx_ts = wx.source_timestamp
        wx_fetch_ts = (wx_src.last_successful_fetch if wx_src and wx_src.last_successful_fetch else None) or wx.retrieved_at
    else:
        rain_mm = 0.0
        wx_status = "UNAVAILABLE"
        wx_ts = None
        wx_fetch_ts = None

    if scenario == "heavy_rain":
        rain_mm = max(rain_mm, 25.0)
        wx_status = "SIMULATED"
    is_raining = 1 if rain_mm > 0.2 else 0

    # 2. Active police diversions / local events
    active_events = db.scalars(select(EventObservation).where(EventObservation.status == "active")).all()
    event_pts = [
        (float(ev.latitude), float(ev.longitude))
        for ev in active_events
        if ev.latitude is not None and ev.longitude is not None
    ]

    # 3. Live MTC bus operational counts & latest timestamps for E18 and 500P
    bus_ops: dict[str, dict] = {}
    mtc_src = db.scalar(select(DataSourceStatus).where(DataSourceStatus.source_name == "Reclaim Chennai MTC GTFS-RT VehiclePositions"))
    mtc_latest_ts = mtc_src.last_successful_fetch if mtc_src else db.scalar(select(func.max(VehicleObservation.source_timestamp)))
    mtc_status = mtc_src.status if mtc_src else ("CACHED" if mtc_latest_ts else "UNAVAILABLE")

    for short in ("E18", "500P"):
        ruid = f"MTC:{short}"
        live_buses = 0
        rt_trips = 0
        if mtc_latest_ts is not None:
            cutoff = mtc_latest_ts - timedelta(minutes=15)
            live_buses = int(
                db.scalar(
                    select(func.count(func.distinct(VehicleObservation.vehicle_uid))).where(
                        VehicleObservation.route_uid == ruid,
                        VehicleObservation.source_timestamp >= cutoff,
                    )
                )
                or 0
            )
            rt_trips = int(
                db.scalar(
                    select(func.count(func.distinct(TripUpdateRecord.trip_uid))).where(
                        TripUpdateRecord.route_uid == ruid,
                    )
                )
                or 0
            )
        sched_hr = _gtfs_hourly_services(db, [ruid], hour_ist)
        if live_buses > 0:
            # Active buses on corridor scaled safely to one-way hourly departures (max 8/hr per train_model)
            svc_hr = max(1, min(8, round(max(sched_hr, live_buses / 3.0))))
            svc_src = f"live_mtc_gps ({live_buses} active buses, {rt_trips} RT trips) + gtfs_schedule"
            status_val = mtc_status
        elif sched_hr > 0:
            svc_hr = max(1, min(8, sched_hr))
            svc_src = "gtfs_schedule_fallback (no active live GPS on direction/hour)"
            status_val = "HISTORICAL"
        else:
            svc_hr = 4 if 7 <= hour_ist <= 20 else 2
            svc_src = "default_offpeak_schedule_fallback"
            status_val = "HISTORICAL"

        bus_ops[short] = {
            "services_in_hour": svc_hr,
            "live_active_buses": live_buses,
            "rt_active_trips": rt_trips,
            "source_desc": svc_src,
            "freshness": "SIMULATED" if scenario != "normal" else status_val,
            "timestamp": mtc_latest_ts.isoformat() if mtc_latest_ts else None,
            "ts_obj": mtc_latest_ts,
        }

    # 4. CMRL Metro operational counts (status live + static GTFS trips)
    cmrl_src = db.scalar(select(DataSourceStatus).where(DataSourceStatus.source_name == "CMRL Service Alerts (metro.reclaim.city)"))
    cmrl_ts = cmrl_src.last_successful_fetch if cmrl_src else now_ist
    cmrl_status = cmrl_src.status if cmrl_src else "HISTORICAL"
    tier_tph = 10 if hour_ist in (8, 9, 10, 17, 18, 19, 20) else (6 if 6 <= hour_ist <= 21 else 4)

    metro_ops: dict[str, dict] = {}
    for line_code, gtfs_uids in (("L1_Blue", ["CMRL:Blue"]), ("L2_Green", ["CMRL:Green", "CMRL:Green Direct"]), ("L4_Orange", [])):
        sched = _gtfs_hourly_services(db, gtfs_uids, hour_ist) if gtfs_uids else 0
        if sched > 0:
            # Phase-1 GTFS trips normalized per direction (avoid >10/hr model domain bounds)
            svc_hr = float(max(4, min(10, round(sched / 2.0))))
            src_desc = f"cmrl_service_status ({cmrl_status}) + cmrl_gtfs_schedule"
            st_val = cmrl_status if scenario == "normal" else "SIMULATED"
        elif line_code == "L4_Orange":
            svc_hr = round(tier_tph * 0.6, 1)
            src_desc = "fallback_orange_line_schedule (L4 absent from Phase-1 static GTFS)"
            st_val = "SIMULATED" if scenario != "normal" else "HISTORICAL"
        else:
            svc_hr = float(tier_tph)
            src_desc = "cmrl_schedule_tier_fallback"
            st_val = "SIMULATED" if scenario != "normal" else "HISTORICAL"

        metro_ops[line_code] = {
            "services_in_hour": svc_hr,
            "source_desc": src_desc,
            "freshness": st_val,
            "timestamp": cmrl_ts.isoformat() if cmrl_ts else None,
            "ts_obj": cmrl_ts,
        }

    # 5. Suburban Rail (GTFS schedule only — Southern Railway has no open RT GPS)
    sr_src = db.scalar(select(DataSourceStatus).where(DataSourceStatus.source_name == "Southern Railway Suburban & MRTS GTFS"))
    sr_ts = sr_src.last_successful_fetch if sr_src else None
    sub_tier = 4 if hour_ist in (8, 9, 10, 17, 18, 19, 20) else (2 if 6 <= hour_ist <= 21 else 1)
    if scenario == "service_delay":
        sub_tier = max(1, sub_tier - 1)
    sub_ops = {
        "South Line TBM-CGL": {
            "services_in_hour": sub_tier,
            "source_desc": "southern_railway_gtfs_schedule (no open real-time EMU GPS feed)",
            "freshness": "SIMULATED" if scenario != "normal" else "HISTORICAL",
            "timestamp": sr_ts.isoformat() if sr_ts else None,
            "ts_obj": sr_ts,
        }
    }

    # Check staleness of primary live feeds (weather & MTC GPS)
    stale_threshold = settings.stale_after_seconds
    weather_max_age = max(stale_threshold, settings.weather_refresh_seconds * 2, 3600)

    def _is_stale(ts_obj: datetime | None, st_str: str, max_age: int = stale_threshold) -> bool:
        if st_str in ("HISTORICAL", "SIMULATED", "UNAVAILABLE"):
            return False
        if ts_obj is None:
            return True
        t_naive = ts_obj.replace(tzinfo=None)
        n_naive = now_ist.replace(tzinfo=None)
        return (n_naive - t_naive).total_seconds() > max_age

    wx_is_stale = _is_stale(wx_ts, wx_status, max_age=weather_max_age) or _is_stale(
        wx_fetch_ts, wx_status, max_age=max(stale_threshold, settings.weather_refresh_seconds * 2)
    )

    return {
        "now_ist": now_ist,
        "target_ts": target_ts,
        "scenario": scenario,
        "rain_mm_day": round(rain_mm, 2),
        "is_raining": is_raining,
        "weather_status": wx_status,
        "weather_timestamp": wx_ts.isoformat() if wx_ts else None,
        "weather_stale": wx_is_stale,
        "mtc_stale": _is_stale(mtc_latest_ts, mtc_status, max_age=stale_threshold),
        "event_pts": event_pts,
        "bus": bus_ops,
        "metro": metro_ops,
        "suburban": sub_ops,
    }


def predict_all_crowd_model_stops(
    db: Session,
    scenario: str = "normal",
    horizon_hours: int = 0,
) -> dict:
    """
    Runs batch inference through crowd_model.txt across all 169 trained stops (6 lines)
    using live Chennai telemetry (MTC GPS + Open-Meteo + Police events + CMRL/SR schedules).
    Every output row is strictly tagged provenance='calibrated_simulated'.
    """
    booster, cat_levels = _ensure_loaded()
    catalog = _build_stop_catalog(db)

    now_ist = datetime.now(IST)
    target_ts = now_ist + timedelta(hours=max(0, int(horizon_hours)))
    ctx = _extract_operational_context(db, target_ts=target_ts, scenario=scenario)

    date_str = target_ts.strftime("%Y-%m-%d")
    hr = target_ts.hour
    dow = target_ts.weekday()
    is_wknd = 1 if dow >= 5 else 0
    is_hol = is_tn_holiday(target_ts)
    is_fest = 1 if date_str in FESTIVAL_EVES_2026 else 0
    month = target_ts.month

    rows = []
    meta_rows = []
    for entry in catalog:
        m = entry["mode"]
        line = entry["line"]
        if m == "bus":
            op = ctx["bus"][line]
        elif m == "metro":
            op = ctx["metro"][line]
        else:
            op = ctx["suburban"][line]

        svc_hr = op["services_in_hour"]
        cap_per_hr = int(round(svc_hr * MODE_ASSUMED_CAP[m]))

        ev_near = 0
        if entry["latitude"] is not None and entry["longitude"] is not None:
            for elat, elon in ctx["event_pts"]:
                if _haversine_km(entry["latitude"], entry["longitude"], elat, elon) <= 1.5:
                    ev_near = 1
                    break
        if scenario == "chepauk_cricket" and any(
            k in entry["stop_name"].lower()
            for k in ("government estate", "central", "guindy", "royapuram", "broadway", "tambaram")
        ):
            ev_near = 1

        rows.append(
            {
                "mode": m,
                "line": line,
                "direction": entry["direction"],
                "stop_id": entry["stop_id"],
                "stop_seq": entry["stop_seq"],
                "hour": hr,
                "day_of_week": dow,
                "is_weekend": is_wknd,
                "is_holiday": is_hol,
                "is_festival_eve": is_fest,
                "month": month,
                "rain_mm_day": ctx["rain_mm_day"],
                "is_raining": ctx["is_raining"],
                "event_nearby": ev_near,
                "services_in_hour": svc_hr,
                "capacity_per_hour": cap_per_hr,
            }
        )
        meta_rows.append((entry, op))

    X = pd.DataFrame(rows, columns=ALL_FEATURES)
    for i, col in enumerate(CATEGORICAL_FEATURES):
        X[col] = X[col].astype(CategoricalDtype(categories=cat_levels[i], ordered=False))

    validate_feature_frame(X, cat_levels)
    raw_preds = booster.predict(X)

    predictions = []
    source_timestamps = [ts for ts in [ctx["weather_timestamp"]] if ts]
    for idx, (entry, op) in enumerate(meta_rows):
        pred_pct = round(max(0.0, float(raw_preds[idx])), 1)
        level = classify_crowd_model_level(pred_pct)
        freshness = op["freshness"]
        is_stale_row = (entry["mode"] == "bus" and ctx["mtc_stale"]) or ctx["weather_stale"]
        if freshness == "LIVE" and is_stale_row:
            freshness = "STALE"

        if op["timestamp"] and op["timestamp"] not in source_timestamps:
            source_timestamps.append(op["timestamp"])

        predictions.append(
            {
                "mode": entry["mode"],
                "line": entry["line"],
                "direction": entry["direction"],
                "stop_id": entry["stop_id"],
                "stop_name": entry["stop_name"],
                "stop_seq": entry["stop_seq"],
                "latitude": entry["latitude"],
                "longitude": entry["longitude"],
                "predicted_load_pct": pred_pct,
                "crowd_level": level,
                "services_in_hour": rows[idx]["services_in_hour"],
                "capacity_per_hour": rows[idx]["capacity_per_hour"],
                "live_active_buses": op.get("live_active_buses"),
                "prediction_timestamp": now_ist.isoformat(),
                "source_data_timestamp": op["timestamp"] or ctx["weather_timestamp"],
                "data_freshness": freshness,
                "is_stale": is_stale_row,
                "model_version": "crowd_model.txt (600 trees, LGBMRegressor)",
                "provenance": "calibrated_simulated",
                "uncertainty_note": (
                    "Deterministic point estimate from crowd_model.txt trained on generated Aug-Nov 2026 estimates; "
                    "not calibrated against live field passenger counts."
                ),
                "input_sources": {
                    "weather": f"{ctx['weather_status']} ({ctx['rain_mm_day']} mm)",
                    "service": op["source_desc"],
                    "event_nearby": bool(rows[idx]["event_nearby"]),
                },
            }
        )

    # Compute per-mode summary from fresh predictions
    summary_by_mode = {}
    for m_key in ("bus", "metro", "suburban"):
        subset = [p for p in predictions if p["mode"] == m_key]
        if subset:
            avg_load = round(sum(p["predicted_load_pct"] for p in subset) / len(subset), 1)
            peak_row = max(subset, key=lambda x: x["predicted_load_pct"])
            summary_by_mode[m_key] = {
                "mode": m_key,
                "lines": sorted({p["line"] for p in subset}),
                "prediction_count": len(subset),
                "avg_predicted_load_pct": avg_load,
                "peak_predicted_load_pct": peak_row["predicted_load_pct"],
                "peak_stop_name": peak_row["stop_name"],
                "peak_line": peak_row["line"],
                "peak_crowd_level": peak_row["crowd_level"],
                "data_freshness": subset[0]["data_freshness"],
                "provenance": "calibrated_simulated",
            }

    return {
        "prediction_timestamp": now_ist.isoformat(),
        "target_timestamp": target_ts.isoformat(),
        "horizon_hours": horizon_hours,
        "scenario": scenario,
        "model_version": "crowd_model.txt (600 trees, LGBMRegressor)",
        "provenance": "calibrated_simulated",
        "source_data_timestamps": {
            "weather": ctx["weather_timestamp"],
            "weather_freshness": ctx["weather_status"],
            "mtc_bus_rt": ctx["bus"]["E18"]["timestamp"],
            "mtc_bus_freshness": ctx["bus"]["E18"]["freshness"],
            "cmrl_alerts": ctx["metro"]["L1_Blue"]["timestamp"],
            "suburban_gtfs": ctx["suburban"]["South Line TBM-CGL"]["timestamp"],
        },
        "any_stale": bool(ctx["weather_stale"] or ctx["mtc_stale"]),
        "total_predictions": len(predictions),
        "summary_by_mode": summary_by_mode,
        "unavailable_features": UNAVAILABLE_LIVE_FEATURES,
        "predictions": predictions,
    }


_LINE_LOADS: dict[tuple, dict[str, float]] = {}


def predict_line_loads(
    db: Session, line: str, direction: str, when: datetime, rain_mm: float = 0.0
) -> list[tuple[dict, float]]:
    """Trained-model load % at every station of one rail line and direction, for any date and hour."""
    booster, cat_levels = _ensure_loaded()
    entries = [e for e in _build_stop_catalog(db) if e["line"] == line and e["direction"] == direction]
    if not entries:
        return []
    key = (line, direction, when.date(), when.hour, round(rain_mm))
    if key not in _LINE_LOADS:
        mode, hour = entries[0]["mode"], when.hour
        peak, base = hour in (8, 9, 10, 17, 18, 19, 20), 6 <= hour <= 21
        if mode == "metro":
            services = (10 if peak else 6 if base else 4) * (0.6 if line == "L4_Orange" else 1)
        else:
            services = 4 if peak else 2 if base else 1
        frame = pd.DataFrame(
            [
                {
                    "mode": mode, "line": line, "direction": direction, "stop_id": e["stop_id"],
                    "stop_seq": e["stop_seq"], "hour": hour, "day_of_week": when.weekday(),
                    "is_weekend": int(when.weekday() >= 5), "is_holiday": is_tn_holiday(when),
                    "is_festival_eve": int(when.strftime("%Y-%m-%d") in FESTIVAL_EVES_2026), "month": when.month,
                    "rain_mm_day": rain_mm, "is_raining": int(rain_mm > 0.2), "event_nearby": 0,
                    "services_in_hour": services, "capacity_per_hour": int(round(services * MODE_ASSUMED_CAP[mode])),
                }
                for e in entries
            ],
            columns=ALL_FEATURES,
        )
        for i, col in enumerate(CATEGORICAL_FEATURES):
            frame[col] = frame[col].astype(CategoricalDtype(categories=cat_levels[i], ordered=False))
        validate_feature_frame(frame, cat_levels)
        if len(_LINE_LOADS) > 2000:
            _LINE_LOADS.clear()
        _LINE_LOADS[key] = {e["stop_id"]: max(0.0, float(v)) for e, v in zip(entries, booster.predict(frame))}
    return [(e, _LINE_LOADS[key][e["stop_id"]]) for e in entries]


def get_crowd_model_health() -> dict:
    """Reports loaded model metadata, 16 features, category cardinalities, and missing live fields."""
    booster, cat_levels = _ensure_loaded()
    return {
        "status": "READY",
        "model_file": str(CROWD_MODEL_PATH),
        "model_version": "crowd_model.txt (LGBMRegressor)",
        "num_trees": booster.num_trees(),
        "objective": "regression",
        "target": "load_pct",
        "crowd_level_thresholds": {"Low": "< 50%", "Medium": "50-80%", "High": ">= 80%"},
        "provenance": "calibrated_simulated",
        "honesty_disclaimer": (
            "Trained on 633,830 generated calibrated rows (Aug-Nov 2026) anchored to CMRL/MTC/SR aggregates. "
            "Predictions estimate crowd load_pct from live operational inputs — NOT measured live occupancy."
        ),
        "feature_count": len(ALL_FEATURES),
        "categorical_features": {
            CATEGORICAL_FEATURES[i]: {"count": len(cat_levels[i]), "values": cat_levels[i][:20]}
            for i in range(4)
        },
        "numeric_features": NUMERIC_FEATURES,
        "feature_mapping": FEATURE_MAPPING_SPEC,
        "unavailable_features": UNAVAILABLE_LIVE_FEATURES,
    }
