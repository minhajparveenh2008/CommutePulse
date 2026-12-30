import json
import logging
from datetime import datetime, timezone
from typing import Any
import pandas as pd
from sqlalchemy.orm import Session
from app.models.entities import RejectedObservation, Route, Stop

logger = logging.getLogger("commutepulse.preprocessing")

VALID_WEATHER = {"clear", "cloudy", "rain", "heavy_rain"}


def log_rejected_record(db: Session | None, source_name: str, reason: str, payload: Any) -> None:
    logger.warning("Rejected observation from %s: %s", source_name, reason)
    if db is not None:
        db.add(
            RejectedObservation(
                source_name=source_name,
                reason=reason,
                raw_payload=json.dumps(payload, default=str)[:1500],
            )
        )
        db.commit()


def validate_single_observation(
    db: Session,
    route_id: int,
    stop_id: int,
    observed_passengers: float,
    weather_condition: str,
    rainfall_mm: float,
    traffic_level: float,
    vehicle_headway_min: float,
    source_name: str,
    timestamp: datetime | None = None,
) -> tuple[bool, str, dict]:
    route = db.get(Route, route_id)
    if route is None:
        reason = f"Unknown route_id={route_id}"
        log_rejected_record(db, source_name, reason, {"route_id": route_id, "stop_id": stop_id})
        return False, reason, {}

    stop = db.get(Stop, stop_id)
    if stop is None or stop.route_id != route_id:
        reason = f"Stop {stop_id} does not belong to route {route_id}"
        log_rejected_record(db, source_name, reason, {"route_id": route_id, "stop_id": stop_id})
        return False, reason, {}

    if observed_passengers < 0 or observed_passengers > route.vehicle_capacity * 2.5:
        reason = f"Outlier passenger count ({observed_passengers}) outside plausible bounds for capacity {route.vehicle_capacity}"
        log_rejected_record(db, source_name, reason, {"route_id": route_id, "observed_passengers": observed_passengers})
        return False, reason, {}

    if weather_condition not in VALID_WEATHER:
        reason = f"Invalid weather_condition={weather_condition}"
        log_rejected_record(db, source_name, reason, {"weather_condition": weather_condition})
        return False, reason, {}

    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    cleaned = {
        "route_id": route_id,
        "stop_id": stop_id,
        "observed_passengers": float(observed_passengers),
        "weather_condition": weather_condition,
        "rainfall_mm": max(0.0, min(300.0, float(rainfall_mm))),
        "traffic_level": max(0.0, min(1.0, float(traffic_level))),
        "vehicle_headway_min": max(1.0, min(120.0, float(vehicle_headway_min))),
        "observation_timestamp": ts,
    }
    return True, "valid", cleaned


def preprocess_dataframe(df: pd.DataFrame, db: Session | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Cleans, deduplicates, normalizes timestamps, and rejects invalid rows with audit logs."""
    rejected: list[dict] = []
    if df.empty:
        return df, rejected

    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"], utc=True, errors="coerce")

    bad_ts = work["timestamp"].isna()
    if bad_ts.any():
        for idx, row in work[bad_ts].iterrows():
            reason = "Unparseable timestamp"
            rejected.append({"index": int(idx), "reason": reason})
            log_rejected_record(db, str(row.get("data_source", "batch")), reason, row.to_dict())
        work = work[~bad_ts]

    # Duplicate removal on (route_id, stop_id, timestamp)
    before = len(work)
    work = work.drop_duplicates(subset=["route_id", "stop_id", "timestamp"], keep="first")
    dup_count = before - len(work)
    if dup_count > 0:
        logger.info("Removed %d duplicate observations during preprocessing.", dup_count)

    # Reject negative counts or impossible capacities
    invalid_mask = (
        (work["historical_passenger_count"] < 0)
        | (work["future_passenger_demand"] < 0)
        | (work["vehicle_capacity"] <= 0)
        | (work["historical_passenger_count"] > work["vehicle_capacity"] * 2.5)
    )
    if invalid_mask.any():
        for idx, row in work[invalid_mask].iterrows():
            reason = "Outlier or negative passenger count"
            rejected.append({"index": int(idx), "reason": reason})
            log_rejected_record(db, str(row.get("data_source", "batch")), reason, row.to_dict())
        work = work[~invalid_mask]

    # Missing numerical imputation using median within mode
    for col in ["rainfall_mm", "temperature_c", "traffic_level", "vehicle_headway_min"]:
        if col in work.columns and work[col].isna().any():
            work[col] = work[col].fillna(work[col].median())

    if "weather_condition" in work.columns:
        work["weather_condition"] = work["weather_condition"].where(
            work["weather_condition"].isin(VALID_WEATHER), "clear"
        )

    work = work.sort_values(["timestamp", "route_id", "stop_id"]).reset_index(drop=True)
    return work, rejected
