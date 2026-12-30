from __future__ import annotations
from datetime import datetime
import joblib
import pandas as pd
from intelligence.predict.features import FEATURE_COLUMNS, build_feature_row
from intelligence.predict.train import QUANTILE_BUNDLE_PATH, train_quantile_models

_BUNDLE_CACHE: dict | None = None


def _get_quantile_bundle() -> dict:
    global _BUNDLE_CACHE
    if _BUNDLE_CACHE is not None:
        return _BUNDLE_CACHE
    if not QUANTILE_BUNDLE_PATH.exists():
        train_quantile_models()
    _BUNDLE_CACHE = joblib.load(QUANTILE_BUNDLE_PATH)
    return _BUNDLE_CACHE


def predict_lambda(
    stop_uid: str,
    route_uid: str,
    mode: str,
    ts: datetime,
    rain_mm: float = 0.0,
    temp_c: float = 30.0,
    event_flag: int = 0,
    delay_min: float = 2.0,
    base_lam_hint: float | None = None,
) -> dict:
    """
    Returns (low=p10, median=p50, high=p90) arrival rate lambda (pax/min)
    from the trained LightGBM quantile bundle (source='simulated' unless real counts supplied).
    """
    bundle = _get_quantile_bundle()
    lag = base_lam_hint if base_lam_hint is not None else (32.0 if mode in ("metro", "suburban_train") else 4.2)
    row = build_feature_row(
        ts=ts,
        stop_uid=stop_uid,
        route_uid=route_uid,
        mode=mode,
        rain_mm=rain_mm,
        temp_c=temp_c,
        event_flag=event_flag,
        delay_min=delay_min,
        lam_lag_15=lag,
        lam_lag_30=lag * 0.95,
        lam_lag_60=lag * 0.90,
    )
    X = pd.DataFrame([row])[FEATURE_COLUMNS]
    p10 = float(max(0.2, bundle["models"]["p10"].predict(X)[0]))
    p50 = float(max(p10, bundle["models"]["p50"].predict(X)[0]))
    p90 = float(max(p50, bundle["models"]["p90"].predict(X)[0]))

    # Scale gently if route capacity differs significantly from reference stop
    if base_lam_hint is not None and base_lam_hint > 0:
        ratio = max(0.3, min(2.5, base_lam_hint / max(1.0, p50)))
        p10, p50, p90 = p10 * ratio, p50 * ratio, p90 * ratio

    return {
        "low": round(p10, 2),
        "median": round(p50, 2),
        "high": round(p90, 2),
        "source": "predicted",
        "quantile_model_source": bundle["source"],
        "confidence": "medium",
    }
