from __future__ import annotations
from datetime import datetime, timedelta
import json
from pathlib import Path
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd

from data_pipeline.validators.geo_time import IST
from intelligence.config import settings
from intelligence.predict.features import FEATURE_COLUMNS, frame_from_history

BASE_DIR = Path(__file__).resolve().parents[2]
MODELS_DIR = BASE_DIR / "intelligence" / "models"
QUANTILE_BUNDLE_PATH = MODELS_DIR / "lgbm_quantile_lambda.joblib"
QUANTILE_REPORT_PATH = MODELS_DIR / "quantile_eval_report.json"

# Empirical CMRL 104-day hourly demand weights (from mtc/db_data.json)
CMRL_HOURLY_SHARE = [
    1.12, 0.0, 0.0, 0.0, 0.27, 0.92, 1.92, 3.46, 7.40, 11.47, 7.86, 4.44,
    4.19, 4.57, 4.60, 4.11, 4.80, 6.76, 10.30, 9.65, 6.24, 3.66, 1.78, 0.46,
]


def _occ_level_from_lambda(lam: float, cap: float) -> str:
    occ = min(1.0, (lam * 10.0) / max(1.0, cap))
    if occ < settings.COLOR_GREEN_MAX:
        return "green"
    if occ <= settings.COLOR_ORANGE_MAX:
        return "orange"
    return "red"


def generate_simulated_lambda_history(n_days: int = 21, seed: int = 42) -> pd.DataFrame:
    """
    Generates simulated stop arrival-rate lambda (pax/min) history calibrated to Chennai's
    CMRL 104-day hourly profile + rain/event/delay shocks. Explicitly tagged source='simulated'.
    """
    rng = np.random.default_rng(seed)
    corridor_stops = [
        ("SRR:TBM", "SRR:40001", "suburban_train", 1200, 38.0),
        ("SRR:GDY", "SRR:40001", "suburban_train", 1200, 42.0),
        ("CMRL:TBM", "CMRL:Blue", "metro", 960, 30.0),
        ("CMRL:GDY", "CMRL:Blue", "metro", 960, 34.0),
        ("MTC:TBM", "MTC:21G", "bus", 65, 4.8),
        ("MTC:GDY", "MTC:21G", "bus", 65, 5.2),
        ("MTC:TNG", "MTC:12G", "bus", 65, 4.5),
        ("CMRL:CEN", "CMRL:Green", "metro", 960, 36.0),
    ]

    start = datetime(2026, 11, 25, 0, 0, tzinfo=IST)
    steps = n_days * 96  # 15-min intervals
    rows = []

    for stop_uid, route_uid, mode, cap, base_peak_lam in corridor_stops:
        prev_lam = base_peak_lam * 0.2
        for idx in range(steps):
            ts = start + timedelta(minutes=15 * idx)
            hr = ts.hour
            dow = ts.weekday()
            hol = 1 if (idx // 96) == 12 else 0
            wknd = 0.65 if (dow >= 5 or hol) else 1.0
            hr_weight = CMRL_HOURLY_SHARE[hr] / 11.47
            rain = float(rng.choice([0.0, 0.0, 0.0, 4.5, 16.0], p=[0.80, 0.05, 0.05, 0.07, 0.03]))
            temp = round(29.0 + 4.0 * np.sin((hr - 8) * np.pi / 12.0) - 0.1 * rain, 1)
            event_flag = 1 if (dow in (4, 5) and 19 <= hr <= 21 and (idx // 96) % 5 == 2) else 0
            delay_min = float(max(0.0, rng.normal(2.5 + 0.25 * rain + 4.0 * event_flag, 1.8)))

            signal = (
                base_peak_lam
                * max(0.08, hr_weight)
                * wknd
                * (1.0 + 0.015 * rain + 0.25 * event_flag + 0.02 * delay_min)
            )
            lam = float(max(0.2, 0.6 * signal + 0.4 * prev_lam + rng.normal(0, base_peak_lam * 0.08)))
            prev_lam = lam

            rows.append(
                {
                    "ts": ts,
                    "stop_uid": stop_uid,
                    "route_uid": route_uid,
                    "mode": mode,
                    "capacity": cap,
                    "hour": hr,
                    "day_of_week": dow,
                    "holiday_flag": hol,
                    "rain_mm": round(rain, 2),
                    "temp_c": temp,
                    "event_flag": event_flag,
                    "delay_min": round(delay_min, 2),
                    "stop_hash": abs(hash(stop_uid)) % 5000,
                    "route_hash": abs(hash(route_uid)) % 2000,
                    "lambda_pax_per_min": round(lam, 3),
                    "source": "simulated",
                }
            )

    return pd.DataFrame(rows)


def train_quantile_models() -> dict:
    """
    Trains three LightGBM quantile regressors (p10, p50, p90) using a strict
    time-based train/test split (first 75% earlier days -> last 25% later days).
    """
    df = generate_simulated_lambda_history(n_days=21, seed=42)
    feat_df = frame_from_history(df)

    # Strict chronological split by timestamp (never random!)
    split_idx = int(len(feat_df) * 0.75)
    tr = feat_df.iloc[:split_idx]
    te = feat_df.iloc[split_idx:]

    X_tr, y_tr = tr[FEATURE_COLUMNS], tr["lambda_pax_per_min"].to_numpy()
    X_te, y_te = te[FEATURE_COLUMNS], te["lambda_pax_per_min"].to_numpy()

    models = {}
    preds = {}
    for q in settings.QUANTILES:
        m = lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            n_estimators=150,
            learning_rate=0.06,
            num_leaves=31,
            random_state=42,
            n_jobs=1,
            verbose=-1,
        )
        m.fit(X_tr, y_tr)
        key = f"p{int(q * 100)}"
        models[key] = m
        preds[key] = np.clip(m.predict(X_te), 0.1, None)

    mae_p50 = float(np.mean(np.abs(y_te - preds["p50"])))
    # Level accuracy (green / orange / red match on held-out later period)
    caps = te["capacity"].to_numpy()
    true_lvls = [_occ_level_from_lambda(yt, c) for yt, c in zip(y_te, caps)]
    pred_lvls = [_occ_level_from_lambda(yp, c) for yp, c in zip(preds["p50"], caps)]
    level_acc = float(np.mean([a == b for a, b in zip(true_lvls, pred_lvls)]) * 100.0)

    # Coverage check: empirical fraction falling inside [p10, p90]
    coverage = float(np.mean((y_te >= preds["p10"]) & (y_te <= preds["p90"])) * 100.0)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    bundle = {
        "source": "simulated",
        "trained_at": datetime.now(IST).isoformat(),
        "feature_cols": FEATURE_COLUMNS,
        "models": models,
        "train_period": f"{tr['ts'].min()} -> {tr['ts'].max()}",
        "test_period": f"{te['ts'].min()} -> {te['ts'].max()}",
        "metrics": {
            "mae_p50_pax_per_min": round(mae_p50, 3),
            "level_accuracy_pct": round(level_acc, 2),
            "interval_coverage_10_90_pct": round(coverage, 2),
            "train_rows": len(tr),
            "test_rows": len(te),
        },
    }
    joblib.dump(bundle, QUANTILE_BUNDLE_PATH)
    report = {k: v for k, v in bundle.items() if k != "models"}
    QUANTILE_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(train_quantile_models(), indent=2))
