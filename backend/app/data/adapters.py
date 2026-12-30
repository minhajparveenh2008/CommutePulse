from datetime import datetime, timedelta, timezone
import logging
import time
import requests
from app.core.config import get_settings

logger = logging.getLogger("commutepulse.adapters")


class WeatherAdapter:
    """Fetches Chennai weather from Open-Meteo (zero-key) with short cache and deterministic fallback."""

    _cache: dict | None = None
    _cache_expires_at: float = 0.0

    @classmethod
    def get_current_weather(cls, rain_spike_sim: bool = False) -> dict:
        if rain_spike_sim:
            return {
                "condition": "heavy_rain",
                "rainfall_mm": 18.5,
                "temperature_c": 26.5,
                "source": "Simulated Monsoon Spike (1-Click Demo)",
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }

        now = time.time()
        if cls._cache and now < cls._cache_expires_at:
            return {**cls._cache, "source": f"{cls._cache['base_source']} (Cached)"}

        settings = get_settings()
        # Try Open-Meteo free API first (no API key required)
        try:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": 13.0827,
                    "longitude": 80.2707,
                    "current": "temperature_2m,rain,weather_code",
                    "timezone": "Asia/Kolkata",
                },
                timeout=2.5,
            )
            if resp.ok:
                cur = resp.json().get("current", {})
                rain_mm = float(cur.get("rain", 0.0) or 0.0)
                temp_c = float(cur.get("temperature_2m", 30.5) or 30.5)
                code = int(cur.get("weather_code", 0) or 0)
                cond = "heavy_rain" if rain_mm >= 7.5 else "rain" if rain_mm > 0.2 else "cloudy" if code >= 2 else "clear"
                payload = {
                    "condition": cond,
                    "rainfall_mm": round(rain_mm, 2),
                    "temperature_c": round(temp_c, 1),
                    "base_source": "Live (Open-Meteo)",
                    "source": "Live (Open-Meteo)",
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                }
                cls._cache = payload
                cls._cache_expires_at = now + 600
                return payload
        except Exception as exc:
            logger.info("Open-Meteo unavailable, using local fallback: %s", exc)

        # Optional OpenWeather fallback if configured
        if settings.openweather_api_key:
            try:
                resp = requests.get(
                    "https://api.openweathermap.org/data/2.5/weather",
                    params={"q": "Chennai,IN", "appid": settings.openweather_api_key, "units": "metric"},
                    timeout=2.5,
                )
                if resp.ok:
                    data = resp.json()
                    rain_mm = float(data.get("rain", {}).get("1h", 0.0))
                    temp_c = float(data.get("main", {}).get("temp", 31.0))
                    cond = "rain" if rain_mm > 0.2 else "clear"
                    payload = {
                        "condition": cond,
                        "rainfall_mm": round(rain_mm, 2),
                        "temperature_c": round(temp_c, 1),
                        "base_source": "Live (OpenWeather)",
                        "source": "Live (OpenWeather)",
                        "fetched_at": datetime.now(timezone.utc).isoformat(),
                    }
                    cls._cache = payload
                    cls._cache_expires_at = now + 600
                    return payload
            except Exception as exc:
                logger.info("OpenWeather fallback failed: %s", exc)

        # Deterministic offline local fallback
        ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
        temp = 33.0 if 11 <= ist_hour <= 15 else 28.5
        return {
            "condition": "clear",
            "rainfall_mm": 0.0,
            "temperature_c": temp,
            "source": "Local Fallback (Estimated)",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }


class TrafficAdapter:
    """Modular TomTom Traffic adapter with offline time-of-day fallback."""

    @staticmethod
    def get_traffic_level(hour: int, rain_mm: float = 0.0, chepauk_sim: bool = False) -> dict:
        settings = get_settings()
        if settings.tomtom_api_key and not chepauk_sim:
            try:
                resp = requests.get(
                    "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json",
                    params={"point": "13.0067,80.2206", "key": settings.tomtom_api_key},
                    timeout=2.5,
                )
                if resp.ok:
                    flow = resp.json().get("flowSegmentData", {})
                    cur_spd = float(flow.get("currentSpeed", 30.0))
                    free_spd = max(1.0, float(flow.get("freeFlowSpeed", 45.0)))
                    congestion = max(0.1, min(1.0, 1.0 - (cur_spd / free_spd)))
                    return {"traffic_level": round(congestion, 3), "source": "Live (TomTom)"}
            except Exception as exc:
                logger.info("TomTom unavailable, using local congestion fallback: %s", exc)

        # Time-of-day Chennai congestion curve
        if 8 <= hour <= 10 or 17 <= hour <= 20:
            base = 0.78
        elif 11 <= hour <= 16:
            base = 0.52
        else:
            base = 0.25
        if rain_mm > 2.0:
            base = min(0.98, base + 0.14)
        if chepauk_sim:
            base = min(0.99, base + 0.16)
        return {"traffic_level": round(base, 3), "source": "Local Fallback (Estimated)"}


class GTFSAdapter:
    """Modular GTFS / GTFS-Realtime status inspector."""

    @staticmethod
    def status() -> dict:
        settings = get_settings()
        return {
            "static_gtfs_configured": bool(settings.gtfs_static_path),
            "gtfs_rt_configured": bool(settings.gtfs_rt_vehicle_positions_url or settings.gtfs_rt_trip_updates_url),
            "active_feed": "Synthetic Chennai GTFS Demo (Local SQLite)",
            "occupancy_note": "Standard GTFS feeds do not guarantee coach-level passenger counts.",
        }
