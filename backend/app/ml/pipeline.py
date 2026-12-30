from __future__ import annotations
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
import xgboost as xgb

from app.core.config import BASE_DIR, get_settings
from app.data.generate_dataset import SYNTHETIC_CSV_PATH, generate_synthetic_dataset
from app.data.preprocessing import preprocess_dataframe
from app.database.init_db import init_db
from app.database.session import SessionLocal
from app.models.entities import (
    ModelMetric,
    ModelVersion,
    PassengerObservation,
    PredictionRecord,
    Route,
    TrainingRun,
)

logger = logging.getLogger("commutepulse.ml")

SAVED_MODELS_DIR = BASE_DIR / "models" / "saved"
EVAL_DIR = BASE_DIR / "models" / "evaluation"
ACTIVE_BUNDLE_PATH = SAVED_MODELS_DIR / "active_model_bundle.joblib"
LATEST_EVAL_PATH = EVAL_DIR / "latest_evaluation.json"

HORIZONS = [15, 30, 60, 120]
WEATHER_MAP = {"clear": 0, "cloudy": 1, "rain": 2, "heavy_rain": 3}
MODE_MAP = {"bus": 0, "suburban_train": 1, "metro": 2}

FEATURE_COLS = [
    "route_id",
    "stop_id",
    "mode_enc",
    "hour",
    "day_of_week",
    "weekend_int",
    "holiday_int",
    "weather_enc",
    "rainfall_mm",
    "temperature_c",
    "traffic_level",
    "vehicle_headway_min",
    "vehicle_capacity",
    "event_indicator",
    "hist_lag_0",
    "hist_lag_1",
    "hist_lag_2",
    "hist_lag_4",
    "roll_mean_4",
    "roll_std_4",
]


def _safe_mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    mask = y_true >= 5.0
    if not np.any(mask):
        denom = np.maximum(np.abs(y_true), 5.0)
        return float(np.mean(np.abs(y_true - y_pred) / denom) * 100.0)
    return float(np.mean(np.abs(y_true[mask] - y_pred[mask]) / y_true[mask]) * 100.0)


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 else 0.0
    mape = _safe_mape(y_true, y_pred)
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 4),
        "mape_safe": round(mape, 2),
        "sample_count": int(len(y_true)),
    }


def _period_label(hour: int) -> str:
    if 7 <= hour <= 10:
        return "Morning Peak"
    if 11 <= hour <= 16:
        return "Midday"
    if 17 <= hour <= 21:
        return "Evening Peak"
    return "Off-Peak"


def engineer_lag_features(df: pd.DataFrame) -> pd.DataFrame:
    """Builds strictly causal past-only lag & rolling features per (route_id, stop_id)."""
    work = df.sort_values(["route_id", "stop_id", "timestamp"]).copy()
    grp = work.groupby(["route_id", "stop_id"], sort=False)["historical_passenger_count"]

    work["hist_lag_0"] = work["historical_passenger_count"]
    work["hist_lag_1"] = grp.shift(1).fillna(work["historical_passenger_count"])
    work["hist_lag_2"] = grp.shift(2).fillna(work["hist_lag_1"])
    work["hist_lag_4"] = grp.shift(4).fillna(work["hist_lag_2"])
    work["roll_mean_4"] = grp.transform(lambda s: s.rolling(4, min_periods=1).mean())
    work["roll_std_4"] = grp.transform(lambda s: s.rolling(4, min_periods=1).std().fillna(0.0))

    work["mode_enc"] = work["transport_mode"].map(MODE_MAP).fillna(0).astype(int)
    work["weather_enc"] = work["weather_condition"].map(WEATHER_MAP).fillna(0).astype(int)
    work["weekend_int"] = work["weekend_indicator"].astype(int)
    work["holiday_int"] = work["holiday_indicator"].astype(int)
    if "event_indicator" not in work.columns:
        work["event_indicator"] = 0
    work["period"] = work["hour"].apply(_period_label)

    # Restore strict global chronological order before splitting
    return work.sort_values(["timestamp", "route_id", "stop_id"]).reset_index(drop=True)


def _load_training_dataframe(db: Session) -> tuple[pd.DataFrame, int]:
    if not SYNTHETIC_CSV_PATH.exists():
        df = generate_synthetic_dataset(n_days=14, seed=42, save_csv=True, load_to_db=True, db=db)
    else:
        df = pd.read_csv(SYNTHETIC_CSV_PATH)

    # Merge any verified real observations from SQLite
    obs_rows = db.scalars(
        select(PassengerObservation)
        .where(PassengerObservation.verification_status == "verified")
        .order_by(PassengerObservation.observation_timestamp)
    ).all()
    routes = {r.id: r for r in db.scalars(select(Route)).all()}

    extra_count = len(obs_rows)
    if obs_rows:
        obs_dicts = []
        for o in obs_rows:
            route = routes.get(o.route_id)
            if not route:
                continue
            ts = o.observation_timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            obs_dicts.append(
                {
                    "timestamp": ts,
                    "route_id": o.route_id,
                    "route_code": route.code,
                    "stop_id": o.stop_id,
                    "stop_name": str(o.stop_id),
                    "transport_mode": route.transport_mode,
                    "hour": ts.hour,
                    "day_of_week": ts.weekday(),
                    "weekend_indicator": ts.weekday() >= 5,
                    "holiday_indicator": False,
                    "weather_condition": o.weather_condition,
                    "rainfall_mm": o.rainfall_mm,
                    "temperature_c": 30.0,
                    "traffic_level": o.traffic_level,
                    "vehicle_headway_min": o.vehicle_headway_min,
                    "historical_passenger_count": o.observed_passengers,
                    "passenger_arrivals": o.observed_passengers * 0.35,
                    "passenger_boardings": o.observed_passengers * 0.32,
                    "passenger_alightings": o.observed_passengers * 0.28,
                    "vehicle_capacity": route.vehicle_capacity,
                    "event_indicator": 0,
                    "is_synthetic": False,
                    "data_source": o.data_source,
                    "verification_status": o.verification_status,
                    "data_quality_status": o.data_quality_status,
                    "target_t15": o.observed_passengers,
                    "target_t30": o.observed_passengers,
                    "target_t60": o.observed_passengers,
                    "target_t120": o.observed_passengers,
                    "future_passenger_demand": o.observed_passengers,
                }
            )
        if obs_dicts:
            df = pd.concat([df, pd.DataFrame(obs_dicts)], ignore_index=True)

    clean_df, _ = preprocess_dataframe(df, db=db)
    feat_df = engineer_lag_features(clean_df)
    return feat_df, extra_count


def train_and_evaluate(
    db: Session,
    trigger_reason: str = "initial_training",
    candidate_version: str | None = None,
    enforce_improvement_gate: bool = False,
) -> dict:
    """
    Chronological train (70%) / validation (15%) / test (15%) pipeline across horizons [15, 30, 60, 120].
    Trains LightGBM, XGBoost, and a HistoricalBaseline; compares them on validation MAE;
    computes empirical validation residual quantiles; and preserves rollback safety.
    """
    SAVED_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)

    feat_df, verified_obs_count = _load_training_dataframe(db)
    n = len(feat_df)
    if n < 500:
        raise ValueError(f"Insufficient training records ({n}). Generate dataset first.")

    # Strict chronological split by unique timestamps (zero leakage across split boundaries)
    unique_ts = np.sort(feat_df["timestamp"].unique())
    t_train_end = unique_ts[int(len(unique_ts) * 0.70)]
    t_val_end = unique_ts[int(len(unique_ts) * 0.85)]

    train_df = feat_df[feat_df["timestamp"] <= t_train_end].copy()
    val_df = feat_df[(feat_df["timestamp"] > t_train_end) & (feat_df["timestamp"] <= t_val_end)].copy()
    test_df = feat_df[feat_df["timestamp"] > t_val_end].copy()

    X_train = train_df[FEATURE_COLS]
    X_val = val_df[FEATURE_COLS]
    X_test = test_df[FEATURE_COLS]

    # Historical / seasonal baseline lookup computed strictly on train_df
    baseline_table = (
        train_df.groupby(["route_id", "stop_id", "hour", "weekend_int"])["target_t15"]
        .mean()
        .to_dict()
    )
    global_mean = float(train_df["target_t15"].mean())

    def _baseline_predict(frame: pd.DataFrame) -> np.ndarray:
        return np.array(
            [
                baseline_table.get((int(r), int(s), int(h), int(w)), global_mean)
                for r, s, h, w in zip(
                    frame["route_id"], frame["stop_id"], frame["hour"], frame["weekend_int"]
                )
            ],
            dtype=float,
        )

    models_by_horizon: dict[str, dict[int, object]] = {"LightGBM": {}, "XGBoost": {}}
    val_preds: dict[str, dict[int, np.ndarray]] = {"LightGBM": {}, "XGBoost": {}, "HistoricalBaseline": {}}
    test_preds: dict[str, dict[int, np.ndarray]] = {"LightGBM": {}, "XGBoost": {}, "HistoricalBaseline": {}}
    residual_quantiles: dict[str, dict[int, tuple[float, float]]] = {"LightGBM": {}, "XGBoost": {}, "HistoricalBaseline": {}}

    base_val_pred = _baseline_predict(val_df)
    base_test_pred = _baseline_predict(test_df)

    for h in HORIZONS:
        target_col = f"target_t{h}"
        y_train = train_df[target_col].to_numpy(dtype=float)
        y_val = val_df[target_col].to_numpy(dtype=float)

        lgbm_model = lgb.LGBMRegressor(
            n_estimators=180,
            learning_rate=0.06,
            num_leaves=31,
            subsample=0.85,
            colsample_bytree=0.85,
            random_state=42 + h,
            verbose=-1,
        )
        lgbm_model.fit(X_train, y_train)

        xgb_model = xgb.XGBRegressor(
            n_estimators=160,
            learning_rate=0.06,
            max_depth=5,
            subsample=0.85,
            colsample_bytree=0.85,
            random_state=42 + h,
            n_jobs=2,
            verbosity=0,
        )
        xgb_model.fit(X_train, y_train)

        models_by_horizon["LightGBM"][h] = lgbm_model
        models_by_horizon["XGBoost"][h] = xgb_model

        val_preds["LightGBM"][h] = np.clip(lgbm_model.predict(X_val), 0.0, None)
        val_preds["XGBoost"][h] = np.clip(xgb_model.predict(X_val), 0.0, None)
        val_preds["HistoricalBaseline"][h] = base_val_pred

        test_preds["LightGBM"][h] = np.clip(lgbm_model.predict(X_test), 0.0, None)
        test_preds["XGBoost"][h] = np.clip(xgb_model.predict(X_test), 0.0, None)
        test_preds["HistoricalBaseline"][h] = base_test_pred

        # Empirical 5%–95% validation residuals for calibrated uncertainty intervals
        for mname in ("LightGBM", "XGBoost", "HistoricalBaseline"):
            resid = y_val - val_preds[mname][h]
            q05, q95 = np.quantile(resid, [0.05, 0.95])
            residual_quantiles[mname][h] = (round(float(q05), 2), round(float(q95), 2))

    # Aggregate overall validation & test metrics across all horizons
    overall_val_metrics: dict[str, dict] = {}
    overall_test_metrics: dict[str, dict] = {}
    horizon_test_metrics: list[dict] = []

    y_val_all = np.concatenate([val_df[f"target_t{h}"].to_numpy(dtype=float) for h in HORIZONS])
    y_test_all = np.concatenate([test_df[f"target_t{h}"].to_numpy(dtype=float) for h in HORIZONS])

    for mname in ("LightGBM", "XGBoost", "HistoricalBaseline"):
        v_pred_all = np.concatenate([val_preds[mname][h] for h in HORIZONS])
        t_pred_all = np.concatenate([test_preds[mname][h] for h in HORIZONS])
        overall_val_metrics[mname] = _compute_metrics(y_val_all, v_pred_all)
        overall_test_metrics[mname] = _compute_metrics(y_test_all, t_pred_all)

        for h in HORIZONS:
            yh_test = test_df[f"target_t{h}"].to_numpy(dtype=float)
            mh = _compute_metrics(yh_test, test_preds[mname][h])
            horizon_test_metrics.append({"model_name": mname, "horizon_minutes": h, **mh})

    # Select winning model strictly by lowest measured validation MAE
    best_model_name = min(overall_val_metrics.keys(), key=lambda k: overall_val_metrics[k]["mae"])
    best_val = overall_val_metrics[best_model_name]
    best_test = overall_test_metrics[best_model_name]

    # Breakdown by route and time period on Test split (+15m primary horizon)
    route_metrics: list[dict] = []
    for rcode, rgrp in test_df.groupby("route_code"):
        idx = rgrp.index
        y_true_r = rgrp["target_t15"].to_numpy(dtype=float)
        pos_mask = test_df.index.isin(idx)
        for mname in ("LightGBM", "XGBoost", "HistoricalBaseline"):
            y_pred_r = test_preds[mname][15][pos_mask]
            rm = _compute_metrics(y_true_r, y_pred_r)
            route_metrics.append({"route_code": str(rcode), "model_name": mname, **rm})

    period_metrics: list[dict] = []
    for period, pgrp in test_df.groupby("period"):
        pos_mask = test_df.index.isin(pgrp.index)
        y_true_p = pgrp["target_t15"].to_numpy(dtype=float)
        for mname in ("LightGBM", "XGBoost", "HistoricalBaseline"):
            y_pred_p = test_preds[mname][15][pos_mask]
            pm = _compute_metrics(y_true_p, y_pred_p)
            period_metrics.append({"period": str(period), "model_name": mname, **pm})

    existing_count = db.scalar(select(func.count(ModelVersion.id))) or 0
    version_tag = candidate_version or f"v1.{existing_count + 1}.0"
    dataset_version = f"chennai-synth-v1+{verified_obs_count}obs"

    # Check promotion gate against current deployed model
    incumbent = db.scalar(
        select(ModelVersion).where(ModelVersion.deployment_status == "deployed").order_by(ModelVersion.id.desc())
    )
    promoted = True
    gate_msg = f"Promoted {version_tag} ({best_model_name}, Val MAE={best_val['mae']:.3f}, Test MAE={best_test['mae']:.3f})."

    if enforce_improvement_gate and incumbent is not None:
        if best_val["mae"] > incumbent.val_mae * 1.005:
            promoted = False
            gate_msg = (
                f"Candidate {version_tag} ({best_model_name}, Val MAE={best_val['mae']:.3f}) did NOT beat "
                f"deployed {incumbent.version} (Val MAE={incumbent.val_mae:.3f}). Preserved incumbent for rollback safety."
            )

    artifact_path = SAVED_MODELS_DIR / f"bundle_{version_tag}.joblib"
    bundle = {
        "version": version_tag,
        "best_model_name": best_model_name,
        "feature_cols": FEATURE_COLS,
        "horizons": HORIZONS,
        "models_by_horizon": models_by_horizon,
        "baseline_table": baseline_table,
        "global_mean": global_mean,
        "residual_quantiles": residual_quantiles,
        "val_metrics": overall_val_metrics,
        "test_metrics": overall_test_metrics,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(bundle, artifact_path)

    if promoted:
        if incumbent is not None:
            incumbent.deployment_status = "archived"
        joblib.dump(bundle, ACTIVE_BUNDLE_PATH)

    ver_row = ModelVersion(
        version=version_tag,
        model_name=best_model_name,
        dataset_version=dataset_version,
        training_records=n,
        val_mae=best_val["mae"],
        test_mae=best_test["mae"],
        val_rmse=best_val["rmse"],
        val_r2=best_val["r2"],
        deployment_status="deployed" if promoted else "rejected",
        artifact_path=str(artifact_path),
        notes=gate_msg,
    )
    db.add(ver_row)

    # Store evaluation metrics in SQLite if promoted (or initial)
    if promoted:
        db.execute(delete(ModelMetric).where(ModelMetric.model_version == version_tag))
        for mname, met in overall_test_metrics.items():
            db.add(
                ModelMetric(
                    model_version=version_tag,
                    model_name=mname,
                    split_name="test",
                    horizon_minutes=None,
                    segment_type="overall",
                    segment_value="all",
                    mae=met["mae"],
                    rmse=met["rmse"],
                    r2=met["r2"],
                    mape_safe=met["mape_safe"],
                    sample_count=met["sample_count"],
                    is_synthetic_eval=True,
                )
            )
        for hm in horizon_test_metrics:
            db.add(
                ModelMetric(
                    model_version=version_tag,
                    model_name=hm["model_name"],
                    split_name="test",
                    horizon_minutes=hm["horizon_minutes"],
                    segment_type="horizon",
                    segment_value=f"+{hm['horizon_minutes']}m",
                    mae=hm["mae"],
                    rmse=hm["rmse"],
                    r2=hm["r2"],
                    mape_safe=hm["mape_safe"],
                    sample_count=hm["sample_count"],
                    is_synthetic_eval=True,
                )
            )

    eval_report = {
        "version": version_tag,
        "selected_model": best_model_name,
        "promoted": promoted,
        "message": gate_msg,
        "is_synthetic_demo": True,
        "overall_validation": overall_val_metrics,
        "overall_test": overall_test_metrics,
        "by_horizon": horizon_test_metrics,
        "by_route": route_metrics,
        "by_period": period_metrics,
        "residual_quantiles_5_95": residual_quantiles,
    }
    LATEST_EVAL_PATH.write_text(json.dumps(eval_report, indent=2), encoding="utf-8")

    # Mark pending verified observations as consumed if promoted
    if promoted and verified_obs_count > 0:
        for o in db.scalars(select(PassengerObservation).where(PassengerObservation.consumed_in_training.is_(False))).all():
            o.consumed_in_training = True

    db.add(
        TrainingRun(
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="completed",
            trigger_reason=trigger_reason,
            candidate_version=version_tag,
            promoted=promoted,
            message=gate_msg,
        )
    )
    db.commit()
    return eval_report


class ModelPredictor:
    """Singleton wrapper around active saved model bundle with lazy loading."""

    _bundle: dict | None = None

    @classmethod
    def get_bundle(cls, db: Session | None = None) -> dict:
        if cls._bundle is not None:
            return cls._bundle
        if ACTIVE_BUNDLE_PATH.exists():
            cls._bundle = joblib.load(ACTIVE_BUNDLE_PATH)
            return cls._bundle
        if db is not None:
            train_and_evaluate(db, trigger_reason="auto_bootstrap")
            cls._bundle = joblib.load(ACTIVE_BUNDLE_PATH)
            return cls._bundle
        raise RuntimeError("No trained model bundle available.")

    @classmethod
    def reload(cls) -> None:
        if ACTIVE_BUNDLE_PATH.exists():
            cls._bundle = joblib.load(ACTIVE_BUNDLE_PATH)

    @classmethod
    def predict_stop_demand(
        cls,
        db: Session,
        route: Route,
        stop_id: int,
        horizon_minutes: int,
        hour: int,
        day_of_week: int,
        weather_condition: str,
        rainfall_mm: float,
        temperature_c: float,
        traffic_level: float,
        headway_min: float,
        recent_counts: list[float],
        chepauk_event: bool = False,
    ) -> dict:
        bundle = cls.get_bundle(db)
        best_name = bundle["best_model_name"]
        effective_h = 15 if horizon_minutes == 0 else horizon_minutes
        if effective_h not in HORIZONS:
            effective_h = 15

        c0 = recent_counts[-1] if recent_counts else route.vehicle_capacity * 0.35
        c1 = recent_counts[-2] if len(recent_counts) >= 2 else c0
        c2 = recent_counts[-3] if len(recent_counts) >= 3 else c1
        c4 = recent_counts[-4] if len(recent_counts) >= 4 else c2
        r_mean = float(np.mean(recent_counts[-4:])) if recent_counts else c0
        r_std = float(np.std(recent_counts[-4:])) if len(recent_counts) >= 2 else 0.0

        if horizon_minutes == 0:
            pred = float(c0)
        else:
            row = pd.DataFrame(
                [
                    {
                        "route_id": route.id,
                        "stop_id": stop_id,
                        "mode_enc": MODE_MAP.get(route.transport_mode, 0),
                        "hour": hour,
                        "day_of_week": day_of_week,
                        "weekend_int": 1 if day_of_week >= 5 else 0,
                        "holiday_int": 0,
                        "weather_enc": WEATHER_MAP.get(weather_condition, 0),
                        "rainfall_mm": rainfall_mm,
                        "temperature_c": temperature_c,
                        "traffic_level": traffic_level,
                        "vehicle_headway_min": headway_min,
                        "vehicle_capacity": route.vehicle_capacity,
                        "event_indicator": 1 if chepauk_event else 0,
                        "hist_lag_0": c0,
                        "hist_lag_1": c1,
                        "hist_lag_2": c2,
                        "hist_lag_4": c4,
                        "roll_mean_4": r_mean,
                        "roll_std_4": r_std,
                    }
                ]
            )[bundle["feature_cols"]]

            if best_name == "HistoricalBaseline":
                key = (route.id, stop_id, hour, 1 if day_of_week >= 5 else 0)
                pred = float(bundle["baseline_table"].get(key, bundle["global_mean"]))
            else:
                model = bundle["models_by_horizon"][best_name][effective_h]
                pred = float(max(1.0, model.predict(row)[0]))

        q05, q95 = bundle["residual_quantiles"][best_name][effective_h]
        low = round(max(0.0, pred + q05), 1)
        high = round(max(low + 2.0, pred + q95), 1)

        return {
            "predicted_demand": round(pred, 1),
            "uncertainty_low": low,
            "uncertainty_high": high,
            "model_used": best_name,
            "model_version": bundle["version"],
            "confidence_label": f"Validation Residual 90% CI ({best_name})",
            "confidence_note": (
                f"Interval [{low:.0f}, {high:.0f}] derived from empirical 5th–95th percentile validation residuals "
                f"({q05:+.1f} / {q95:+.1f} pax) on chronological synthetic demo splits."
            ),
        }


def run_controlled_retraining(db: Session, force: bool = False) -> dict:
    settings = get_settings()
    pending_count = (
        db.scalar(
            select(func.count(PassengerObservation.id)).where(
                PassengerObservation.verification_status == "verified",
                PassengerObservation.consumed_in_training.is_(False),
            )
        )
        or 0
    )

    if not force and pending_count < settings.retrain_min_observations:
        msg = (
            f"Retraining deferred: {pending_count} new verified observations pending "
            f"(minimum threshold is {settings.retrain_min_observations})."
        )
        run = TrainingRun(
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            status="skipped",
            trigger_reason="threshold_check",
            candidate_version=None,
            promoted=False,
            message=msg,
        )
        db.add(run)
        db.commit()
        return {"promoted": False, "status": "skipped", "message": msg}

    report = train_and_evaluate(
        db=db,
        trigger_reason="forced_demo_retrain" if force else "observation_threshold_met",
        enforce_improvement_gate=True,
    )
    if report["promoted"]:
        ModelPredictor.reload()
    return report


def compute_drift_status(db: Session) -> tuple[bool, str]:
    recent = db.scalars(
        select(PredictionRecord)
        .where(PredictionRecord.actual_demand.is_not(None))
        .order_by(PredictionRecord.id.desc())
        .limit(20)
    ).all()
    incumbent = db.scalar(
        select(ModelVersion).where(ModelVersion.deployment_status == "deployed").order_by(ModelVersion.id.desc())
    )
    if not recent or incumbent is None:
        return False, "No post-deployment actual vs predicted residuals logged yet; drift nominal."

    recent_mae = float(np.mean([abs(r.abs_error or 0.0) for r in recent]))
    if recent_mae > incumbent.val_mae * 1.35:
        return True, (
            f"Concept drift signal: recent {len(recent)}-sample live MAE ({recent_mae:.2f}) exceeds "
            f"validation baseline ({incumbent.val_mae:.2f}) by >35%."
        )
    return False, (
        f"Recent {len(recent)}-sample MAE ({recent_mae:.2f}) within nominal range of "
        f"validation MAE ({incumbent.val_mae:.2f})."
    )


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        res = train_and_evaluate(session, trigger_reason="cli_script")
        print(json.dumps({"version": res["version"], "selected_model": res["selected_model"], "overall_test": res["overall_test"]}, indent=2))
