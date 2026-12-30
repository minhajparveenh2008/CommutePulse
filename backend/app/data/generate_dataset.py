from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.core.config import BASE_DIR
from app.database.init_db import init_db
from app.database.session import SessionLocal
from app.models.entities import HistoricalDemand, Route, Stop

SYNTHETIC_CSV_PATH = BASE_DIR / "datasets" / "synthetic" / "chennai_synthetic_demand.csv"


def _mode_base_demand(mode: str, capacity: int) -> float:
    if mode == "suburban_train":
        return capacity * 0.28
    if mode == "metro":
        return capacity * 0.24
    return capacity * 0.34


def generate_synthetic_dataset(
    n_days: int = 14,
    seed: int = 42,
    save_csv: bool = True,
    load_to_db: bool = True,
    db: Session | None = None,
) -> pd.DataFrame:
    """
    Generates a seeded, reproducible synthetic Chennai transit demand dataset
    (14 days × 96 15-min intervals × ~31 route-stops ≈ 41,664 records; configurable via n_days).
    Every record is explicitly tagged `is_synthetic=True` and `verification_status='synthetic_demo'`.
    """
    rng = np.random.default_rng(seed)

    own_session = False
    if db is None:
        init_db()
        db = SessionLocal()
        own_session = True

    try:
        routes = {r.id: r for r in db.scalars(select(Route)).all()}
        stops = db.scalars(select(Stop).order_by(Stop.route_id, Stop.sequence)).all()

        # Align 15-min grid ending near fixed reference date for deterministic reproducibility
        start_ts = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
        intervals = n_days * 96  # 15-min slots per day

        # Pre-generate citywide weather & Chepauk event timeline
        timestamps = [start_ts + timedelta(minutes=15 * i) for i in range(intervals)]
        weather_conds = []
        rain_series = []
        temp_series = []
        event_series = []

        rain_state = 0.0
        for idx, ts in enumerate(timestamps):
            ist_ts = ts + timedelta(hours=5, minutes=30)
            hour = ist_ts.hour
            # Occasional monsoon rain spells
            if rng.random() < 0.03:
                rain_state = float(rng.uniform(3.0, 22.0))
            else:
                rain_state = max(0.0, rain_state * 0.78 - (0.3 if rng.random() < 0.4 else 0.0))
            rain_mm = round(rain_state, 2)
            cond = "heavy_rain" if rain_mm >= 8.0 else "rain" if rain_mm > 0.3 else "cloudy" if rng.random() < 0.2 else "clear"
            temp = round(29.0 + 4.5 * np.sin((hour - 8) * np.pi / 12.0) - (0.15 * rain_mm) + rng.normal(0, 0.5), 1)

            # Chepauk cricket / stadium evening event on certain weekend/Friday evenings
            is_event = int((ist_ts.weekday() in (4, 5, 6)) and (19 <= hour <= 22) and (idx // 96) % 4 == 2)
            weather_conds.append(cond)
            rain_series.append(rain_mm)
            temp_series.append(temp)
            event_series.append(is_event)

        rows: list[dict] = []
        for stop in stops:
            route = routes[stop.route_id]
            cap = route.vehicle_capacity
            base = _mode_base_demand(route.transport_mode, cap)
            interchange_mult = 1.32 if stop.is_interchange else 0.88
            chepauk_boost_stop = 1.45 if "Chepauk" in stop.name or "Beach" in stop.name or "Guindy" in stop.name else 1.05
            seq_factor = 1.0 + 0.06 * np.sin(stop.sequence / 2.0)

            prev_demand = base * 0.4
            series_rows: list[dict] = []

            for idx, ts in enumerate(timestamps):
                ist_ts = ts + timedelta(hours=5, minutes=30)
                hour = ist_ts.hour
                minute = ist_ts.minute
                dow = ist_ts.weekday()
                weekend = dow >= 5
                holiday = int((idx // 96) == 10)  # One simulated public holiday

                time_float = hour + minute / 60.0
                # Bimodal commuter demand curve
                morning_peak = np.exp(-0.5 * ((time_float - 8.75) / 1.15) ** 2)
                evening_peak = np.exp(-0.5 * ((time_float - 18.25) / 1.35) ** 2)
                midday = 0.35 * np.exp(-0.5 * ((time_float - 13.5) / 2.2) ** 2)
                night_drop = 0.12 if (hour < 5 or hour >= 23) else 1.0

                wknd_mult = 0.62 if (weekend or holiday) else 1.0
                rain_mm = rain_series[idx]
                cond = weather_conds[idx]
                temp = temp_series[idx]
                event_flag = event_series[idx]

                # Mode-specific sensitivity to rain & traffic
                traffic = float(
                    np.clip(
                        0.22 + 0.55 * max(morning_peak, evening_peak) * wknd_mult + 0.012 * rain_mm + 0.15 * event_flag + rng.normal(0, 0.05),
                        0.08,
                        0.99,
                    )
                )
                headway = float(
                    np.clip(
                        route.typical_headway_min * (1.0 + 0.35 * traffic + 0.015 * rain_mm + rng.normal(0, 0.08)),
                        3.0,
                        45.0,
                    )
                )

                # Rain shifts some bus riders to metro/suburban while delaying buses (bunching)
                weather_mult = (
                    1.18 if (rain_mm > 2.0 and route.transport_mode in ("metro", "suburban_train"))
                    else 1.12 if (rain_mm > 2.0 and route.transport_mode == "bus")
                    else 1.0
                )
                event_mult = (chepauk_boost_stop if event_flag else 1.0)

                raw_signal = (
                    base
                    * interchange_mult
                    * seq_factor
                    * (0.28 + 1.25 * morning_peak + 1.18 * evening_peak + midday)
                    * wknd_mult
                    * night_drop
                    * weather_mult
                    * event_mult
                    * (1.0 + 0.15 * (headway / route.typical_headway_min - 1.0))
                )
                # Autoregressive persistence
                current_demand = float(np.clip(0.55 * raw_signal + 0.45 * prev_demand + rng.normal(0, base * 0.07), 2.0, cap * 1.18))
                prev_demand = current_demand

                arrivals = float(np.clip(current_demand * rng.uniform(0.32, 0.48), 1.0, cap * 0.6))
                boardings = float(np.clip(min(arrivals * 1.05, cap * 0.45), 1.0, cap * 0.55))
                alightings = float(np.clip(boardings * rng.uniform(0.65, 1.12), 0.5, cap * 0.5))

                series_rows.append(
                    {
                        "timestamp": ts,
                        "route_id": route.id,
                        "route_code": route.code,
                        "stop_id": stop.id,
                        "stop_name": stop.name,
                        "transport_mode": route.transport_mode,
                        "hour": hour,
                        "day_of_week": dow,
                        "weekend_indicator": bool(weekend),
                        "holiday_indicator": bool(holiday),
                        "weather_condition": cond,
                        "rainfall_mm": rain_mm,
                        "temperature_c": temp,
                        "traffic_level": round(traffic, 3),
                        "vehicle_headway_min": round(headway, 2),
                        "historical_passenger_count": round(current_demand, 2),
                        "passenger_arrivals": round(arrivals, 2),
                        "passenger_boardings": round(boardings, 2),
                        "passenger_alightings": round(alightings, 2),
                        "vehicle_capacity": cap,
                        "event_indicator": event_flag,
                        "is_synthetic": True,
                        "data_source": "Synthetic Demonstration Generator",
                        "verification_status": "synthetic_demo",
                        "data_quality_status": "valid",
                    }
                )

            # Align strictly future targets (15, 30, 60, 120 mins = +1, +2, +4, +8 steps)
            n_series = len(series_rows)
            for i in range(n_series):
                series_rows[i]["target_t15"] = series_rows[min(i + 1, n_series - 1)]["historical_passenger_count"]
                series_rows[i]["target_t30"] = series_rows[min(i + 2, n_series - 1)]["historical_passenger_count"]
                series_rows[i]["target_t60"] = series_rows[min(i + 4, n_series - 1)]["historical_passenger_count"]
                series_rows[i]["target_t120"] = series_rows[min(i + 8, n_series - 1)]["historical_passenger_count"]
                series_rows[i]["future_passenger_demand"] = series_rows[i]["target_t15"]

            # Drop last 8 rows where +120m horizon would wrap/clamp
            rows.extend(series_rows[:-8])

        df = pd.DataFrame(rows).sort_values(["timestamp", "route_id", "stop_id"]).reset_index(drop=True)

        if save_csv:
            SYNTHETIC_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(SYNTHETIC_CSV_PATH, index=False)

        if load_to_db:
            existing = db.scalar(select(func.count(HistoricalDemand.id)).where(HistoricalDemand.is_synthetic.is_(True)))
            if not existing:
                # Store a representative chronological subset (up to 15,000 rows) in SQLite for fast inspection
                # while full CSV supports ML training directly.
                sample_df = df.iloc[::2].head(15000) if len(df) > 15000 else df
                records = [
                    HistoricalDemand(
                        timestamp=row["timestamp"].to_pydatetime(),
                        route_id=int(row["route_id"]),
                        stop_id=int(row["stop_id"]),
                        transport_mode=str(row["transport_mode"]),
                        hour=int(row["hour"]),
                        day_of_week=int(row["day_of_week"]),
                        weekend_indicator=bool(row["weekend_indicator"]),
                        holiday_indicator=bool(row["holiday_indicator"]),
                        weather_condition=str(row["weather_condition"]),
                        rainfall_mm=float(row["rainfall_mm"]),
                        temperature_c=float(row["temperature_c"]),
                        traffic_level=float(row["traffic_level"]),
                        vehicle_headway_min=float(row["vehicle_headway_min"]),
                        historical_passenger_count=float(row["historical_passenger_count"]),
                        passenger_arrivals=float(row["passenger_arrivals"]),
                        passenger_boardings=float(row["passenger_boardings"]),
                        passenger_alightings=float(row["passenger_alightings"]),
                        vehicle_capacity=int(row["vehicle_capacity"]),
                        future_passenger_demand=float(row["future_passenger_demand"]),
                        data_source="Synthetic Demonstration Generator",
                        verification_status="synthetic_demo",
                        is_synthetic=True,
                        data_quality_status="valid",
                    )
                    for _, row in sample_df.iterrows()
                ]
                db.bulk_save_objects(records)
                db.commit()

        return df
    finally:
        if own_session:
            db.close()


def regenerate_synthetic_db(n_days: int = 14, seed: int = 42) -> pd.DataFrame:
    init_db()
    with SessionLocal() as db:
        db.execute(delete(HistoricalDemand).where(HistoricalDemand.is_synthetic.is_(True)))
        db.commit()
        return generate_synthetic_dataset(n_days=n_days, seed=seed, save_csv=True, load_to_db=True, db=db)
