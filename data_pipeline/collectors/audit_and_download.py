from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import requests

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"

HEADERS = {
    "User-Agent": "CommutePulse-Hackathon-Collector/1.0 (Chennai Public Transit Research)",
    "Accept": "application/json, text/html, */*",
}

SOURCES = [
    ("cmrl_phpdt", "cmrl", "https://commuters-data.chennaimetrorail.org/phpdt", "phpdt.html"),
    ("reclaim_api_docs", "mtc", "https://api.reclaimchennai.city/docs/", "reclaim_docs.html"),
    ("reclaim_openapi", "mtc", "https://api.reclaimchennai.city/openapi.json", "reclaim_openapi.json"),
    ("reclaim_feeds_catalog", "mtc", "https://maps.reclaim.city/gtfs/feeds.json", "feeds.json"),
    ("mtc_rt_vehicle_positions", "mtc", "https://maps.reclaim.city/mapsv2/rt/vehicle_positions.json", "rt_vehicle_positions.json"),
    ("mtc_rt_trip_updates", "mtc", "https://maps.reclaim.city/mapsv2/rt/trip_updates.json", "rt_trip_updates.json"),
    ("mtc_rt_status", "mtc", "https://maps.reclaim.city/mapsv2/rt/status.json", "rt_status.json"),
    ("mtc_live_vehicles", "mtc", "https://maps.reclaim.city/mapsv2/live/vehicles.json", "live_vehicles.json"),
    ("mtc_live_now", "mtc", "https://maps.reclaim.city/mapsv2/live/now.json", "live_now.json"),
    ("reclaim_transit_systems", "mtc", "https://api.reclaim.city/transit/v1/systems", "transit_systems.json"),
    ("reclaim_transit_buses", "mtc", "https://api.reclaim.city/transit/v1/buses?system=mtc", "transit_buses.json"),
    ("mtc_live_map_page", "mtc", "https://mtc.reclaimchennai.city/", "mtc_live_map.html"),
    ("mtc_historical_db_page", "mtc", "https://mtc.reclaimchennai.city/db/", "mtc_db.html"),
    ("sr_press_release_1218", "suburban", "https://sr.indianrailways.gov.in/documents/press-release/preview/1218", "sr_1218.html"),
    ("cmrl_home", "cmrl", "https://chennaimetrorail.org/", "cmrl_home.html"),
    (
        "open_meteo_chennai",
        "weather",
        "https://api.open-meteo.com/v1/forecast?latitude=13.0827&longitude=80.2707&current=temperature_2m,relative_humidity_2m,rain,precipitation,weather_code&hourly=temperature_2m,precipitation,rain,weather_code&forecast_days=2&timezone=Asia/Kolkata",
        "open_meteo_chennai.json",
    ),
]


def _fetch_one(item: tuple[str, str, str, str]) -> dict:
    name, folder, url, filename = item
    out_path = RAW_DIR / folder / filename
    out_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "source_name": name,
        "folder": folder,
        "url": url,
        "saved_path": str(out_path),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "status_code": None,
        "content_type": None,
        "bytes": 0,
        "summary": None,
        "error": None,
    }
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10, allow_redirects=True)
        entry["status_code"] = resp.status_code
        entry["content_type"] = resp.headers.get("Content-Type", "")
        entry["bytes"] = len(resp.content)
        if resp.ok:
            out_path.write_bytes(resp.content)
            if "json" in entry["content_type"].lower() or filename.endswith(".json"):
                try:
                    data = resp.json()
                    if isinstance(data, dict):
                        entry["summary"] = {
                            "type": "dict",
                            "keys": list(data.keys())[:20],
                            "counts": {k: len(v) for k, v in data.items() if isinstance(v, (list, dict))},
                        }
                    elif isinstance(data, list):
                        entry["summary"] = {
                            "type": "list",
                            "len": len(data),
                            "sample_keys": list(data[0].keys())[:15] if data and isinstance(data[0], dict) else None,
                        }
                except Exception as exc:
                    entry["summary"] = f"JSON parse failed: {exc}"
            else:
                text = resp.text[:4000]
                title_m = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
                links = re.findall(r"""(?:href|src)=["']([^"']+\.(?:csv|json|xlsx|pdf|zip|js)[^"']*)["']""", resp.text, re.I)
                api_hints = re.findall(r"""https?://[^\s"'<>]+(?:api|json|csv|gtfs|ridership|phpdt)[^\s"'<>]*""", resp.text, re.I)
                entry["summary"] = {
                    "title": title_m.group(1).strip() if title_m else None,
                    "asset_links": list(dict.fromkeys(links))[:20],
                    "api_hints": list(dict.fromkeys(api_hints))[:20],
                }
        else:
            entry["error"] = f"HTTP {resp.status_code}: {resp.text[:250]}"
    except Exception as exc:
        entry["error"] = str(exc)
    print(f"[{entry['status_code'] or 'ERR'}] {entry['source_name']} ({entry['bytes']} bytes)", flush=True)
    return entry


def inspect_sources() -> list[dict]:
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_fetch_one, SOURCES))
    audit_path = RAW_DIR / "audit_results.json"
    audit_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    res = inspect_sources()
    for r in res:
        print(f"[{r['status_code'] or 'ERR'}] {r['source_name']} ({r['bytes']} bytes) -> {r['summary'] or r['error']}")
