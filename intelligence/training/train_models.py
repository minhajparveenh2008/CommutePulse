from __future__ import annotations
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
import xgboost as xgb

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

BASE_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = BASE_DIR / "backend"
for p in (str(BASE_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database.session import SessionLocal  # noqa: E402
from app.models.entities import (  # noqa: E402
    ModelMetric,
    ModelVersion,
    RidershipObservation,
    Route,
    Stop,
    TrafficObservation,
    TrainingRun,
    TripUpdateRecord,
)
from data_pipeline.validators.geo_time import IST  # noqa: E402

MODELS_DIR = BASE_DIR / "intelligence" / "models"
TRAINING_REPORT_PATH = MODELS_DIR / "training_report.json"


def _eval_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 and np.var(y_true) > 1e-6 else 0.0
    mask = np.abs(y_true) >= 5.0
    mape_safe = float(np.mean(np.abs(y_true[mask] - y_pred[mask]) / np.abs(y_true[mask])) * 100.0) if np.any(mask) else None
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 4),
        "mape_safe": round(mape_safe, 2) if mape_safe is not None else None,
        "sample_count": int(len(y_true)),
    }


def _record_model_a_insufficient(db: Session, version_tag: str) -> dict:
    """Honest assessment of Model A (stop-level passenger demand) against real Chennai public labels."""
    agg_count = db.scalar(select(func.count(RidershipObservation.id))) or 0
    note = (
        f"BLOCKED / DATA INSUFFICIENT for Model A (Stop-Level Passenger Demand): "
        f"Public Chennai sources provide {agg_count} aggregate/profile records "
        "(CMRL 44 monthly totals, MTC 54 annual totals, CMRL 24 hourly normalized profile shares), "
        "which are NOT timestamped stop-level or vehicle-level passenger counts. "
        "Aggregate passenger counts are never artificially disaggregated. "
        "CommutePulse uses Model B (Estimated Crowd-Pressure Index) + Model C (Trained Delay/Speed) instead."
    )
    db.execute(delete(ModelVersion).where(ModelVersion.model_task == "model_a_demand"))
    db.add(
        ModelVersion(
            model_task="model_a_demand",
            version=version_tag,
            algorithm="BLOCKED",
            dataset_name="CMRL Monthly PDF + MTC Official + CMRL 104d Profile (No stop-level labels)",
            training_records=0,
            val_mae=None,
            test_mae=None,
            test_rmse=None,
            test_r2=None,
            status="DATA INSUFFICIENT",
            deployment_status="blocked",
            artifact_path=None,
            notes=note,
        )
    )
    db.add(
        TrainingRun(
            model_task="model_a_demand",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="DATA INSUFFICIENT",
            trigger_reason="label_audit",
            candidate_version=version_tag,
            promoted=False,
            message=note,
        )
    )
    return {
        "model_task": "model_a_demand",
        "status": "DATA INSUFFICIENT",
        "reason": note,
        "valid_stop_level_labels": 0,
        "aggregate_records_available": agg_count,
    }


def _train_model_c1_delay(db: Session, version_tag: str) -> dict:
    """Trains LightGBM, XGBoost, HistoricalMean, and SeasonalNaive on real MTC GTFS-RT stop arrival delays."""
    rows = db.execute(
        select(
            TripUpdateRecord.route_uid,
            TripUpdateRecord.stop_uid,
            TripUpdateRecord.stop_sequence,
            TripUpdateRecord.delay_seconds,
            TripUpdateRecord.source_timestamp,
            TripUpdateRecord.predicted_arrival_ts,
            Stop.latitude,
            Stop.longitude,
        )
        .join(Stop, Stop.stop_uid == TripUpdateRecord.stop_uid)
        .where(TripUpdateRecord.delay_seconds.is_not(None))
        .order_by(TripUpdateRecord.source_timestamp, TripUpdateRecord.trip_uid, TripUpdateRecord.stop_sequence)
    ).all()

    if len(rows) < 200:
        msg = f"Insufficient real GTFS-RT TripUpdate delay records ({len(rows)} < 200)."
        db.add(
            TrainingRun(
                model_task="model_c1_delay",
                started_at=datetime.now(timezone.utc),
                finished_at=datetime.now(timezone.utc),
                status="DATA INSUFFICIENT",
                trigger_reason="delay_training",
                candidate_version=version_tag,
                promoted=False,
                message=msg,
            )
        )
        return {"model_task": "model_c1_delay", "status": "DATA INSUFFICIENT", "reason": msg}

    df = pd.DataFrame(
        [
            {
                "route_uid": r.route_uid,
                "stop_uid": r.stop_uid,
                "stop_sequence": r.stop_sequence,
                "delay_seconds": float(np.clip(r.delay_seconds, -3600, 3600)),
                "ts": (r.predicted_arrival_ts or r.source_timestamp),
                "lat": float(r.latitude),
                "lon": float(r.longitude),
            }
            for r in rows
        ]
    )
    df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert(IST)
    df["hour_ist"] = df["ts"].dt.hour
    df["minute_ist"] = df["ts"].dt.minute
    df["dow"] = df["ts"].dt.weekday
    df["route_code_hash"] = df["route_uid"].apply(lambda x: abs(hash(x)) % 5000)
    df["stop_code_hash"] = df["stop_uid"].apply(lambda x: abs(hash(x)) % 10000)
    df = df.sort_values(["ts", "route_uid", "stop_sequence"]).reset_index(drop=True)

    # Strict chronological split 70 / 15 / 15
    n = len(df)
    i_tr = int(n * 0.70)
    i_va = int(n * 0.85)
    tr_df = df.iloc[:i_tr].copy()
    va_df = df.iloc[i_tr:i_va].copy()
    te_df = df.iloc[i_va:].copy()

    # Leak-free route & sequence priors computed STRICTLY from tr_df
    global_mean = float(tr_df["delay_seconds"].mean())
    route_prior = tr_df.groupby("route_uid")["delay_seconds"].mean().to_dict()
    route_hr_prior = tr_df.groupby(["route_uid", "hour_ist"])["delay_seconds"].mean().to_dict()

    for part in (tr_df, va_df, te_df):
        part["route_prior_delay"] = part["route_uid"].map(route_prior).fillna(global_mean)

    feat_cols = ["route_code_hash", "stop_code_hash", "stop_sequence", "hour_ist", "minute_ist", "dow", "lat", "lon", "route_prior_delay"]
    X_tr, y_tr = tr_df[feat_cols], tr_df["delay_seconds"].to_numpy()
    X_va, y_va = va_df[feat_cols], va_df["delay_seconds"].to_numpy()
    X_te, y_te = te_df[feat_cols], te_df["delay_seconds"].to_numpy()

    lgbm = lgb.LGBMRegressor(n_estimators=160, learning_rate=0.06, num_leaves=31, random_state=42, n_jobs=1, verbose=-1)
    lgbm.fit(X_tr, y_tr)
    xgbm = xgb.XGBRegressor(n_estimators=140, learning_rate=0.06, max_depth=5, random_state=42, n_jobs=1, verbosity=0)
    xgbm.fit(X_tr, y_tr)

    preds_va = {
        "LightGBM": lgbm.predict(X_va),
        "XGBoost": xgbm.predict(X_va),
        "HistoricalMean": np.full(len(y_va), global_mean),
        "SeasonalNaive": np.array([route_hr_prior.get((r, h), route_prior.get(r, global_mean)) for r, h in zip(va_df["route_uid"], va_df["hour_ist"])]),
    }
    preds_te = {
        "LightGBM": lgbm.predict(X_te),
        "XGBoost": xgbm.predict(X_te),
        "HistoricalMean": np.full(len(y_te), global_mean),
        "SeasonalNaive": np.array([route_hr_prior.get((r, h), route_prior.get(r, global_mean)) for r, h in zip(te_df["route_uid"], te_df["hour_ist"])]),
    }

    val_metrics = {k: _eval_metrics(y_va, v) for k, v in preds_va.items()}
    test_metrics = {k: _eval_metrics(y_te, v) for k, v in preds_te.items()}
    best_algo = min(val_metrics.keys(), key=lambda k: val_metrics[k]["mae"])

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    artifact_path = MODELS_DIR / f"model_c1_delay_{version_tag}.joblib"
    joblib.dump(
        {
            "version": version_tag,
            "best_algorithm": best_algo,
            "feature_cols": feat_cols,
            "models": {"LightGBM": lgbm, "XGBoost": xgbm},
            "route_prior": route_prior,
            "global_mean": global_mean,
            "val_metrics": val_metrics,
            "test_metrics": test_metrics,
        },
        artifact_path,
    )

    best_te = test_metrics[best_algo]
    best_va = val_metrics[best_algo]
    db.execute(delete(ModelMetric).where(ModelMetric.model_task == "model_c1_delay", ModelMetric.model_version == version_tag))
    for algo, met in test_metrics.items():
        db.add(
            ModelMetric(
                model_task="model_c1_delay",
                model_version=version_tag,
                algorithm=algo,
                split_name="test",
                mae=met["mae"],
                rmse=met["rmse"],
                r2=met["r2"],
                mape_safe=met["mape_safe"],
                sample_count=met["sample_count"],
                is_real_data=True,
            )
        )

    for prev in db.scalars(select(ModelVersion).where(ModelVersion.model_task == "model_c1_delay", ModelVersion.deployment_status == "deployed")).all():
        prev.deployment_status = "archived"

    db.add(
        ModelVersion(
            model_task="model_c1_delay",
            version=version_tag,
            algorithm=best_algo,
            dataset_name="Reclaim Chennai MTC GTFS-RT TripUpdates (delay_seconds)",
            training_records=n,
            val_mae=best_va["mae"],
            test_mae=best_te["mae"],
            test_rmse=best_te["rmse"],
            test_r2=best_te["r2"],
            status="READY FOR DEMONSTRATION",
            deployment_status="deployed",
            artifact_path=str(artifact_path),
            notes=f"Trained on {n} real MTC GTFS-RT stop arrival delay observations (chronological 70/15/15 split).",
        )
    )
    db.add(
        TrainingRun(
            model_task="model_c1_delay",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="READY FOR DEMONSTRATION",
            trigger_reason="real_trip_updates_training",
            candidate_version=version_tag,
            promoted=True,
            message=f"Model C1 ({best_algo}) trained on {n} real MTC delay labels: Test MAE={best_te['mae']}s, R2={best_te['r2']}.",
        )
    )

    return {
        "model_task": "model_c1_delay",
        "status": "READY FOR DEMONSTRATION",
        "selected_algorithm": best_algo,
        "records": n,
        "artifact_path": str(artifact_path),
        "validation_metrics": val_metrics,
        "test_metrics": test_metrics,
    }


def _train_model_c2_speed(db: Session, version_tag: str) -> dict:
    """Trains LightGBM, XGBoost, and Baselines on real Chennai observed road-segment bus speeds (NO congestion leakage)."""
    rows = db.scalars(select(TrafficObservation).order_by(TrafficObservation.id)).all()
    if len(rows) < 100:
        return {"model_task": "model_c2_speed", "status": "DATA INSUFFICIENT", "records": len(rows)}

    df = pd.DataFrame(
        [
            {
                "segment_id": r.segment_id,
                "length_m": r.length_m,
                "free_flow_kmph": r.free_flow_kmph,
                "speed_kmph_typical": r.speed_kmph_typical,
                "buses_last_hour": r.buses_last_hour,
                "lat": r.latitude or 13.05,
                "lon": r.longitude or 80.24,
                "speed_kmph_now": r.speed_kmph_now,
            }
            for r in rows
        ]
    ).drop_duplicates(subset=["segment_id"], keep="last").reset_index(drop=True)

    # Deterministic spatial-ordered split (70 / 15 / 15) — congestion excluded to prevent leakage!
    n = len(df)
    i_tr, i_va = int(n * 0.70), int(n * 0.85)
    tr_df, va_df, te_df = df.iloc[:i_tr], df.iloc[i_tr:i_va], df.iloc[i_va:]

    feat_cols = ["length_m", "free_flow_kmph", "speed_kmph_typical", "buses_last_hour", "lat", "lon"]
    X_tr, y_tr = tr_df[feat_cols], tr_df["speed_kmph_now"].to_numpy()
    X_va, y_va = va_df[feat_cols], va_df["speed_kmph_now"].to_numpy()
    X_te, y_te = te_df[feat_cols], te_df["speed_kmph_now"].to_numpy()

    lgbm = lgb.LGBMRegressor(n_estimators=120, learning_rate=0.05, num_leaves=24, random_state=42, n_jobs=1, verbose=-1)
    lgbm.fit(X_tr, y_tr)
    xgbm = xgb.XGBRegressor(n_estimators=120, learning_rate=0.05, max_depth=4, random_state=42, n_jobs=1, verbosity=0)
    xgbm.fit(X_tr, y_tr)

    global_mean = float(y_tr.mean())
    preds_va = {
        "LightGBM": lgbm.predict(X_va),
        "XGBoost": xgbm.predict(X_va),
        "HistoricalMean": np.full(len(y_va), global_mean),
        "TypicalSpeedBaseline": va_df["speed_kmph_typical"].to_numpy(),
    }
    preds_te = {
        "LightGBM": lgbm.predict(X_te),
        "XGBoost": xgbm.predict(X_te),
        "HistoricalMean": np.full(len(y_te), global_mean),
        "TypicalSpeedBaseline": te_df["speed_kmph_typical"].to_numpy(),
    }

    val_metrics = {k: _eval_metrics(y_va, v) for k, v in preds_va.items()}
    test_metrics = {k: _eval_metrics(y_te, v) for k, v in preds_te.items()}
    best_algo = min(val_metrics.keys(), key=lambda k: val_metrics[k]["mae"])

    artifact_path = MODELS_DIR / f"model_c2_speed_{version_tag}.joblib"
    joblib.dump(
        {
            "version": version_tag,
            "best_algorithm": best_algo,
            "feature_cols": feat_cols,
            "models": {"LightGBM": lgbm, "XGBoost": xgbm},
            "val_metrics": val_metrics,
            "test_metrics": test_metrics,
        },
        artifact_path,
    )

    best_te = test_metrics[best_algo]
    best_va = val_metrics[best_algo]
    db.execute(delete(ModelMetric).where(ModelMetric.model_task == "model_c2_speed", ModelMetric.model_version == version_tag))
    for algo, met in test_metrics.items():
        db.add(
            ModelMetric(
                model_task="model_c2_speed",
                model_version=version_tag,
                algorithm=algo,
                split_name="test",
                mae=met["mae"],
                rmse=met["rmse"],
                r2=met["r2"],
                mape_safe=met["mape_safe"],
                sample_count=met["sample_count"],
                is_real_data=True,
            )
        )

    for prev in db.scalars(select(ModelVersion).where(ModelVersion.model_task == "model_c2_speed", ModelVersion.deployment_status == "deployed")).all():
        prev.deployment_status = "archived"

    db.add(
        ModelVersion(
            model_task="model_c2_speed",
            version=version_tag,
            algorithm=best_algo,
            dataset_name="Reclaim Chennai Observed Bus Speeds (api.reclaim.city/traffic/v1/chennai/speeds)",
            training_records=n,
            val_mae=best_va["mae"],
            test_mae=best_te["mae"],
            test_rmse=best_te["rmse"],
            test_r2=best_te["r2"],
            status="READY FOR DEMONSTRATION",
            deployment_status="deployed",
            artifact_path=str(artifact_path),
            notes=f"Trained on {n} real Chennai road segments (target=speed_kmph_now, congestion excluded to prevent leakage).",
        )
    )
    db.add(
        TrainingRun(
            model_task="model_c2_speed",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="READY FOR DEMONSTRATION",
            trigger_reason="real_road_speeds_training",
            candidate_version=version_tag,
            promoted=True,
            message=f"Model C2 ({best_algo}) trained on {n} real Chennai segments: Test MAE={best_te['mae']} km/h, R2={best_te['r2']}.",
        )
    )
    return {
        "model_task": "model_c2_speed",
        "status": "READY FOR DEMONSTRATION",
        "selected_algorithm": best_algo,
        "records": n,
        "artifact_path": str(artifact_path),
        "validation_metrics": val_metrics,
        "test_metrics": test_metrics,
    }


def run_full_training(db: Session) -> dict:
    existing = db.scalar(select(func.count(ModelVersion.id)).where(ModelVersion.model_task == "model_c1_delay")) or 0
    version_tag = f"v2.{existing + 1}.0"

    res_a = _record_model_a_insufficient(db, version_tag)
    res_c1 = _train_model_c1_delay(db, version_tag)
    res_c2 = _train_model_c2_speed(db, version_tag)
    db.commit()

    report = {
        "generated_at": datetime.now(IST).isoformat(),
        "version": version_tag,
        "model_a_demand": res_a,
        "model_c1_delay": res_c1,
        "model_c2_speed": res_c2,
    }
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    TRAINING_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    with SessionLocal() as session:
        rep = run_full_training(session)
        print(json.dumps(rep, indent=2))
