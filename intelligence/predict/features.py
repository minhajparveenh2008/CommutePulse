from __future__ import annotations
from datetime import datetime
import pandas as pd

# Official Tamil Nadu / Indian public holidays (2026) — deterministic fallback if `holidays` pkg absent
TN_HOLIDAYS_2026 = {
    "2026-01-01", "2026-01-15", "2026-01-26", "2026-04-14",
    "2026-05-01", "2026-08-15", "2026-10-02", "2026-11-08", "2026-12-25",
}

FEATURE_COLUMNS = [
    "hour",
    "day_of_week",
    "holiday_flag",
    "rain_mm",
    "temp_c",
    "event_flag",
    "delay_min",
    "stop_hash",
    "route_hash",
    "mode_enc",
    "lam_lag_15",
    "lam_lag_30",
    "lam_lag_60",
]

MODE_ENC = {"bus": 0, "suburban_train": 1, "metro": 2}


def is_tn_holiday(dt: datetime) -> int:
    return 1 if dt.strftime("%Y-%m-%d") in TN_HOLIDAYS_2026 else 0


def build_feature_row(
    ts: datetime,
    stop_uid: str,
    route_uid: str,
    mode: str,
    rain_mm: float,
    temp_c: float,
    event_flag: int,
    delay_min: float,
    lam_lag_15: float,
    lam_lag_30: float,
    lam_lag_60: float,
) -> dict:
    return {
        "hour": ts.hour,
        "day_of_week": ts.weekday(),
        "holiday_flag": is_tn_holiday(ts),
        "rain_mm": float(rain_mm),
        "temp_c": float(temp_c),
        "event_flag": int(event_flag),
        "delay_min": float(delay_min),
        "stop_hash": abs(hash(stop_uid)) % 5000,
        "route_hash": abs(hash(route_uid)) % 2000,
        "mode_enc": MODE_ENC.get(mode, 0),
        "lam_lag_15": float(lam_lag_15),
        "lam_lag_30": float(lam_lag_30),
        "lam_lag_60": float(lam_lag_60),
    }


def frame_from_history(df: pd.DataFrame) -> pd.DataFrame:
    work = df.sort_values(["stop_uid", "ts"]).copy()
    grp = work.groupby("stop_uid", sort=False)["lambda_pax_per_min"]
    work["lam_lag_15"] = grp.shift(1).fillna(work["lambda_pax_per_min"])
    work["lam_lag_30"] = grp.shift(2).fillna(work["lam_lag_15"])
    work["lam_lag_60"] = grp.shift(4).fillna(work["lam_lag_30"])
    work["mode_enc"] = work["mode"].map(MODE_ENC).fillna(0).astype(int)
    return work.sort_values(["ts", "stop_uid"]).reset_index(drop=True)
