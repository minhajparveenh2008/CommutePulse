import asyncio
import logging
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.services.simulation_service import simulation_state
from data_pipeline.collectors.live_collector import collect_mtc_live, collect_weather_and_traffic
from intelligence.predict.crowd_model_service import refresh_crowd_model_cache

logger = logging.getLogger("commutepulse.scheduler")


async def run_periodic_refresh(stop_event: asyncio.Event) -> None:
    """Periodically polls live MTC GTFS-RT (25s), Traffic (120s), and Weather (600s), then refreshes crowd_model cache."""
    settings = get_settings()
    last_traffic = 0.0
    last_weather = 0.0

    loop = asyncio.get_running_loop()
    while not stop_event.is_set():
        now = loop.time()
        try:
            def _tick():
                nonlocal last_traffic, last_weather
                with SessionLocal() as db:
                    collect_mtc_live(db, prefer_live=True)
                    if (now - last_traffic) >= settings.traffic_refresh_seconds or (now - last_weather) >= settings.weather_refresh_seconds:
                        collect_weather_and_traffic(db, prefer_live=True)
                        last_traffic = now
                        last_weather = now
                    refresh_crowd_model_cache(db, scenario=simulation_state.scenario)

            await asyncio.to_thread(_tick)
        except Exception as exc:
            logger.warning("Scheduled live refresh tick failed (preserving cached data): %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.mtc_rt_refresh_seconds)
        except asyncio.TimeoutError:
            pass
