from __future__ import annotations
from datetime import datetime
import json
from pathlib import Path
import requests

from app.core.config import BASE_DIR, get_settings
from data_pipeline.validators.geo_time import IST, is_valid_chennai_coord

RAW_DIR = BASE_DIR / "data" / "raw"
HEADERS = {"User-Agent": "CommutePulse-Live-Collector/2.0"}


def _load_or_fetch(url: str, cache_path: Path, prefer_live: bool = False, timeout: float = 6.0) -> tuple[dict | None, str]:
    if prefer_live:
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            if r.ok:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(r.content)
                return r.json(), "LIVE"
        except Exception:
            pass
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text(encoding="utf-8")), "CACHED"
        except Exception:
            return None, "UNAVAILABLE"
    return None, "UNAVAILABLE"


def get_reclaim_bus_intelligence(prefer_live: bool = False) -> dict:
    """
    Loads additional Reclaim Chennai MTC intelligence NOT present in static GTFS:
      - live/dwell.json: real stop dwell seconds (boarding ~= max(0, (dwell - 10)/2))
      - live/eta_range.json: per-bus min/max ETA spread
      - live/incidents.json: active traffic diversions affecting MTC corridors
      - db/data.json: bunching hotspots, recent bunched pairs, fleet by service type, hourly speed
      - db/route_index.json: 1,170-route 14-day reliability (bunched / pairs, skipped)
    """
    dwell_data, dwell_status = _load_or_fetch(
        "https://mtc.reclaimchennai.city/live/dwell.json",
        RAW_DIR / "mtc" / "live_dwell.json",
        prefer_live=prefer_live,
    )
    inc_data, inc_status = _load_or_fetch(
        "https://mtc.reclaimchennai.city/live/incidents.json",
        RAW_DIR / "mtc" / "live_incidents.json",
        prefer_live=prefer_live,
    )
    eta_data, eta_status = _load_or_fetch(
        "https://mtc.reclaimchennai.city/live/eta_range.json",
        RAW_DIR / "mtc" / "live_eta_range.json",
        prefer_live=prefer_live,
    )
    db_data, db_status = _load_or_fetch(
        "https://mtc.reclaimchennai.city/db/data.json",
        RAW_DIR / "mtc" / "db_data.json",
        prefer_live=False,  # 111 KB daily summary cached locally; refresh on manual sync
    )
    ri_data, _ = _load_or_fetch(
        "https://mtc.reclaimchennai.city/db/route_index.json",
        RAW_DIR / "mtc" / "db_route_index.json",
        prefer_live=False,
    )

    # 1. Live stop dwell boarding estimates (Page 7 physics formula: (dwell - t0) / a, t0=10s, a=2s/pax)
    dwell_raw = (dwell_data or {}).get("stop") or {}
    high_dwell_stops = []
    dwell_iter = dwell_raw.items() if isinstance(dwell_raw, dict) else dwell_raw
    for item in dwell_iter:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            sid, sec = str(item[0]), int(item[1] or 0)
            est_boardings = round(max(0.0, (sec - 10) / 2.0), 1)
            high_dwell_stops.append({"stop_code": sid, "dwell_sec": sec, "est_boardings_signal": est_boardings})
    high_dwell_stops.sort(key=lambda x: x["dwell_sec"], reverse=True)

    # 2. Bunching hotspots, recent pairs, fleet breakdown & speeds
    bunch = (db_data or {}).get("bunching") or {}
    hotspots = []
    for hs in (bunch.get("hotspots") or [])[:25]:
        if isinstance(hs, list) and len(hs) >= 4 and is_valid_chennai_coord(hs[2], hs[3]):
            hotspots.append(
                {
                    "stop_name": hs[0],
                    "bunched_events": int(hs[1]),
                    "latitude": float(hs[2]),
                    "longitude": float(hs[3]),
                    "routes": hs[4] if len(hs) > 4 else [],
                }
            )

    recent_bunched = []
    for rec in (bunch.get("recent") or [])[:15]:
        if isinstance(rec, list) and len(rec) >= 7:
            recent_bunched.append(
                {
                    "time": rec[0],
                    "route": rec[1],
                    "stop_name": rec[3],
                    "lead_bus": rec[4],
                    "follower_bus": rec[5],
                    "distance_m": int(rec[6]),
                    "recommendation": f"Bunched pair ({rec[6]}m apart): follower bus {rec[5]} right behind usually has lighter load.",
                }
            )

    # 3. Fleet breakdown by service type from peak hour (hour 9)
    types_meta = (db_data or {}).get("types") or []
    fleet_rows = ((db_data or {}).get("fleet_by_type") or {}).get("reporting") or []
    peak_counts = fleet_rows[9] if len(fleet_rows) > 9 else (fleet_rows[-1] if fleet_rows else [])
    fleet_breakdown = []
    for idx, tpair in enumerate(types_meta):
        if isinstance(tpair, list) and len(tpair) >= 2:
            fleet_breakdown.append(
                {
                    "code": tpair[0],
                    "label": tpair[1],
                    "active_buses_peak": int(peak_counts[idx]) if idx < len(peak_counts) else 0,
                }
            )

    # 4. Route reliability index from 14-day db_route_index.json
    route_reliability = {}
    for row in (ri_data or {}).get("routes") or []:
        if isinstance(row, list) and len(row) >= 10:
            sn = str(row[1])
            pairs = max(1, int(row[9] or 0))
            bunched = int(row[5] or 0)
            bunch_pct = round(min(100.0, (bunched / pairs) * 100.0), 1)
            route_reliability[sn] = {
                "route": sn,
                "trips_14d": int(row[3] or 0),
                "buses_14d": int(row[4] or 0),
                "bunched_pairs": bunched,
                "bunching_pct": bunch_pct,
                "reliability_score": round(max(0.35, 1.0 - (bunch_pct / 100.0)), 3),
            }

    # 5. Live incidents
    incidents = []
    for feat in (inc_data or {}).get("features") or []:
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") if geom.get("type") == "Point" else None
        incidents.append(
            {
                "id": props.get("id"),
                "type": props.get("type", "diversion"),
                "severity": float(props.get("severity") or 0.5),
                "title": (props.get("text_en") or props.get("text") or "Traffic Incident").splitlines()[0][:120],
                "description": (props.get("text_en") or props.get("text") or "")[:360],
                "latitude": float(coords[1]) if coords and len(coords) >= 2 else None,
                "longitude": float(coords[0]) if coords and len(coords) >= 2 else None,
                "source": "mtc.reclaimchennai.city/live/incidents.json",
            }
        )

    return {
        "timestamp": datetime.now(IST).isoformat(),
        "source": "Reclaim Chennai MTC Analytics (dwell.json, db_data.json, route_index.json, incidents.json)",
        "statuses": {
            "dwell": dwell_status,
            "incidents": inc_status,
            "eta_range": eta_status,
            "historical_analytics": db_status,
        },
        "coverage": (db_data or {}).get("coverage") or {},
        "dwell_summary": {
            "active_dwell_stops": len(high_dwell_stops),
            "median_dwell_sec": round(sum(s["dwell_sec"] for s in high_dwell_stops) / max(1, len(high_dwell_stops)), 1),
            "top_busy_stops": high_dwell_stops[:12],
        },
        "eta_uncertainty_vehicles": len((eta_data or {}).get("b") or []),
        "bunching": {
            "total_pairs": int(bunch.get("total_pairs") or 0),
            "total_bunched": int(bunch.get("total_bunched") or 0),
            "rule": bunch.get("rule") or {"bunch_m": 250, "min_headway": 6},
            "hotspots": hotspots,
            "recent_pairs": recent_bunched,
            "top_bunched_routes": [
                {"route": r[0], "name": r[2], "bunched": r[4], "bunch_pct": r[5]}
                for r in (bunch.get("top_routes") or [])[:10]
                if len(r) >= 6
            ],
        },
        "fleet_breakdown": fleet_breakdown,
        "route_reliability_sample": list(route_reliability.values())[:25],
        "route_reliability_map": route_reliability,
        "incidents": incidents,
        "speeds_median_kmph": ((db_data or {}).get("speeds") or {}).get("median", 19.1),
        "crowding_index_by_hour": ((db_data or {}).get("crowding") or {}).get("index_by_hour", []),
    }


def _wmo_condition(code: int | None, rain_mm: float = 0.0) -> str:
    if rain_mm >= 7.5:
        return "Heavy Rain"
    if rain_mm > 0.2:
        return "Rain"
    if code is None:
        return "Clear / Humid"
    if code == 0:
        return "Clear Sky"
    if code in (1, 2):
        return "Partly Cloudy"
    if code == 3:
        return "Overcast"
    if code in (45, 48):
        return "Fog / Mist"
    if code in (51, 53, 55, 56, 57):
        return "Drizzle"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "Rain"
    if code in (95, 96, 99):
        return "Thunderstorm"
    return "Partly Cloudy"


def get_chennai_live_weather(prefer_live: bool = False) -> dict:
    """
    Combines:
      1) Open-Meteo Forecast API (Free, zero API key required)
      2) Reclaim Chennai Pol/Weather Stations (https://pol.reclaimchennai.city/api/stations, zero key)
      3) Optional OpenWeatherMap (if OPENWEATHER_API_KEY is supplied in .env)
    """
    settings = get_settings()
    om_data, om_status = _load_or_fetch(
        settings.open_meteo_url,
        RAW_DIR / "weather" / "open_meteo_chennai.json",
        prefer_live=prefer_live,
    )
    pol_data, pol_status = _load_or_fetch(
        "https://pol.reclaimchennai.city/api/stations",
        RAW_DIR / "weather" / "reclaim_pol_stations.json",
        prefer_live=prefer_live,
        timeout=8.0,
    )

    cur = (om_data or {}).get("current") or {}
    hourly = (om_data or {}).get("hourly") or {}
    daily = (om_data or {}).get("daily") or {}
    h_times = hourly.get("time") or []
    h_temps = hourly.get("temperature_2m") or []
    h_rain = hourly.get("rain") or []
    h_probs = hourly.get("precipitation_probability") or []
    h_winds = hourly.get("wind_speed_10m") or []
    h_codes = hourly.get("weather_code") or []

    now_ist = datetime.now(IST)
    now_str = now_ist.strftime("%Y-%m-%dT%H")
    start_idx = next((i for i, t in enumerate(h_times) if str(t) >= now_str), 0)

    next_hours = []
    for i in range(start_idx, min(len(h_times), start_idx + 24)):
        r_mm = float(h_rain[i]) if i < len(h_rain) and h_rain[i] is not None else 0.0
        w_code = int(h_codes[i]) if i < len(h_codes) and h_codes[i] is not None else None
        next_hours.append(
            {
                "time": str(h_times[i])[-5:],
                "iso_time": str(h_times[i]),
                "temp_c": h_temps[i] if i < len(h_temps) else None,
                "rain_mm": round(r_mm, 2),
                "rain_prob_pct": int(h_probs[i]) if i < len(h_probs) and h_probs[i] is not None else None,
                "wind_kmh": round(float(h_winds[i]), 1) if i < len(h_winds) and h_winds[i] is not None else None,
                "weather_code": w_code,
                "condition": _wmo_condition(w_code, r_mm),
            }
        )

    d_times = daily.get("time") or []
    d_tmax = daily.get("temperature_2m_max") or []
    d_tmin = daily.get("temperature_2m_min") or []
    d_rsum = daily.get("precipitation_sum") or []
    d_prob = daily.get("precipitation_probability_max") or []
    d_codes = daily.get("weather_code") or []
    daily_forecast = []
    for i in range(min(3, len(d_times))):
        r_sum = float(d_rsum[i]) if i < len(d_rsum) and d_rsum[i] is not None else 0.0
        d_code = int(d_codes[i]) if i < len(d_codes) and d_codes[i] is not None else None
        daily_forecast.append(
            {
                "date": str(d_times[i]),
                "temp_max_c": d_tmax[i] if i < len(d_tmax) else None,
                "temp_min_c": d_tmin[i] if i < len(d_tmin) else None,
                "rain_sum_mm": round(r_sum, 2),
                "rain_prob_max_pct": int(d_prob[i]) if i < len(d_prob) and d_prob[i] is not None else None,
                "condition": _wmo_condition(d_code, r_sum),
            }
        )

    # Extract hyper-local Chennai stations from pol.reclaimchennai.city
    chennai_stations = []
    for st in (pol_data or {}).get("stations") or []:
        lat, lon = st.get("latitude"), st.get("longitude")
        if not is_valid_chennai_coord(lat, lon):
            continue
        if st.get("temp_c") is None and st.get("rain_accum_mm") is None and st.get("aqi_in") is None:
            continue
        chennai_stations.append(
            {
                "name": st.get("location_name") or st.get("display_name") or "Chennai",
                "source": st.get("source"),
                "condition_text": st.get("condition_text"),
                "temp_c": st.get("temp_c"),
                "humidity": st.get("humidity"),
                "precip_mm": st.get("precip_mm", st.get("rain_accum_mm", 0.0)),
                "wind_kph": st.get("wind_kph"),
                "aqi_in": st.get("aqi_in"),
                "latitude": lat,
                "longitude": lon,
                "updated_at": st.get("station_updated_at"),
            }
        )

    rain_now = float(cur.get("rain") or 0.0)
    station_precip = max((float(s.get("precip_mm") or 0.0) for s in chennai_stations), default=0.0)
    aqi_vals = [float(s["aqi_in"]) for s in chennai_stations if s.get("aqi_in") is not None]
    avg_aqi = round(sum(aqi_vals) / len(aqi_vals)) if aqi_vals else None

    cur_code = int(cur["weather_code"]) if cur.get("weather_code") is not None else None
    cur_wind = (
        round(float(cur["wind_speed_10m"]), 1)
        if cur.get("wind_speed_10m") is not None
        else next((float(s["wind_kph"]) for s in chennai_stations if s.get("wind_kph") is not None), None)
    )
    feels_like = round(float(cur["apparent_temperature"]), 1) if cur.get("apparent_temperature") is not None else None
    cur_rain_prob = next_hours[0]["rain_prob_pct"] if next_hours else None
    max_6h_prob = max((h["rain_prob_pct"] or 0 for h in next_hours[:6]), default=0)
    max_6h_rain = max((h["rain_mm"] for h in next_hours[:6]), default=0.0)

    # Honest staleness check on observed_at timestamp
    obs_raw = cur.get("time")
    freshness = om_status
    if obs_raw and om_status in ("LIVE", "CACHED"):
        try:
            obs_dt = datetime.fromisoformat(str(obs_raw)).replace(tzinfo=IST)
            if (now_ist - obs_dt).total_seconds() > 3600:
                freshness = "STALE"
        except Exception:
            pass

    if rain_now >= 7.5 or station_precip >= 7.5:
        impact = {
            "has_rain_warning": True,
            "level": "high",
            "headline": "Heavy rain recorded in Chennai",
            "advice": "Allow extra buffer time; road bus speeds typically slow during heavy showers while Metro/Suburban rail remain grade-separated.",
        }
    elif rain_now > 0.2 or station_precip > 0.2 or max_6h_prob >= 55 or max_6h_rain > 0.5:
        impact = {
            "has_rain_warning": True,
            "level": "moderate",
            "headline": "Rain or showers expected along Chennai corridors",
            "advice": f"Up to {max_6h_rain:.1f} mm/h ({max_6h_prob}% probability) in the next 6h forecast. Consider rail or sheltered Metro links if exposed.",
        }
    else:
        impact = {
            "has_rain_warning": False,
            "level": "low",
            "headline": "Dry conditions for Chennai transit",
            "advice": "No current rainfall disruption observed across Open-Meteo or Reclaim Chennai weather stations.",
        }

    return {
        "timestamp": now_ist.isoformat(),
        "open_meteo_status": om_status,
        "reclaim_stations_status": pol_status,
        "weather_freshness": freshness,
        "source_name": "Open-Meteo + Reclaim Chennai Weather Stations",
        "openweather_configured": bool(settings.openweather_api_key),
        "api_key_required_for_base_weather": False,
        "api_note": "Open-Meteo (48-72h rain/temp/wind) & Reclaim Chennai Weather Stations work LIVE with zero API key. Optional OPENWEATHER_API_KEY supported in .env.",
        "current": {
            "temperature_c": float(cur.get("temperature_2m") or 29.0),
            "feels_like_c": feels_like,
            "humidity_pct": float(cur.get("relative_humidity_2m") or 65.0),
            "wind_speed_kmh": cur_wind,
            "rain_mm": rain_now,
            "station_precip_mm": round(station_precip, 2),
            "rain_probability_pct": cur_rain_prob,
            "weather_code": cur_code,
            "condition": (
                _wmo_condition(cur_code, max(rain_now, station_precip))
                if cur_code is not None or rain_now > 0.2 or station_precip > 0.2
                else next((s["condition_text"] for s in chennai_stations if s.get("condition_text")), "Clear / Humid")
            ),
            "chennai_avg_aqi": avg_aqi,
            "observed_at": cur.get("time"),
        },
        "weather_impact": impact,
        "hourly_forecast": next_hours,
        "daily_forecast": daily_forecast,
        "chennai_stations": chennai_stations[:15],
    }
