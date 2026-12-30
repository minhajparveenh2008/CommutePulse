from __future__ import annotations
from datetime import datetime
import threading
import time
from sqlalchemy.orm import Session

from app.core.config import get_settings
from data_pipeline.validators.geo_time import IST
from intelligence.predict.crowd_load_adapter import predict_all_crowd_model_stops

_CACHE_LOCK = threading.Lock()
_IN_FLIGHT_LOCK = threading.Lock()
_PREDICTION_CACHE: dict[tuple[str, int], dict] = {}
_LAST_COMPUTED_MONO: dict[tuple[str, int], float] = {}


def get_cached_crowd_predictions(
    db: Session,
    scenario: str = "normal",
    horizon_hours: int = 0,
    force_refresh: bool = False,
) -> dict:
    """
    Returns cached crowd_model.txt predictions when fresh (<= mtc_rt_refresh_seconds)
    and prevents duplicate concurrent inference jobs via _IN_FLIGHT_LOCK.
    Marks old snapshots stale transparently using source_data_timestamps.
    """
    settings = get_settings()
    key = (scenario, max(0, int(horizon_hours)))
    now_mono = time.monotonic()

    with _CACHE_LOCK:
        cached = _PREDICTION_CACHE.get(key)
        last_mono = _LAST_COMPUTED_MONO.get(key, 0.0)
        if cached is not None and not force_refresh and (now_mono - last_mono) < settings.mtc_rt_refresh_seconds:
            return {**cached, "cache_hit": True, "cache_age_seconds": round(now_mono - last_mono, 1)}

    # Prevent duplicate concurrent recomputations for the same snapshot
    with _IN_FLIGHT_LOCK:
        now_mono = time.monotonic()
        with _CACHE_LOCK:
            cached = _PREDICTION_CACHE.get(key)
            last_mono = _LAST_COMPUTED_MONO.get(key, 0.0)
            if cached is not None and not force_refresh and (now_mono - last_mono) < settings.mtc_rt_refresh_seconds:
                return {**cached, "cache_hit": True, "cache_age_seconds": round(now_mono - last_mono, 1)}

        fresh = predict_all_crowd_model_stops(db, scenario=scenario, horizon_hours=key[1])
        fresh["cache_hit"] = False
        fresh["cache_age_seconds"] = 0.0
        fresh["refreshed_at"] = datetime.now(IST).isoformat()
        with _CACHE_LOCK:
            _PREDICTION_CACHE[key] = fresh
            _LAST_COMPUTED_MONO[key] = time.monotonic()
        return fresh


def refresh_crowd_model_cache(db: Session, scenario: str = "normal") -> dict:
    """Triggered by the background live scheduler after MTC GPS / Weather updates arrive."""
    return get_cached_crowd_predictions(db, scenario=scenario, horizon_hours=0, force_refresh=True)
