from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import requests

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}

TARGETS = [
    ("gtfs_mtc", "mtc/mtc_gtfs.zip", "https://maps.reclaim.city/gtfs/mtc.zip"),
    ("gtfs_cmrl", "cmrl/chennai_metro_gtfs.zip", "https://maps.reclaim.city/gtfs/chennai-metro.zip"),
    ("gtfs_suburban", "suburban/chennai_suburban_gtfs.zip", "https://maps.reclaim.city/gtfs/chennai-suburban.zip"),
    ("mtc_vehicles_info", "mtc/vehicles_info.json", "https://maps.reclaim.city/mapsv2/rt/vehicles_info.json"),
    ("cmrl_service_alerts_status", "cmrl/service_alerts_status.json", "https://metro.reclaim.city/rt/chennai/status.json"),
    ("traffic_chennai_summary", "traffic/chennai_summary.json", "https://api.reclaim.city/traffic/v1/chennai"),
    ("traffic_chennai_alerts", "traffic/chennai_alerts.json", "https://api.reclaim.city/traffic/v1/chennai/alerts"),
    ("traffic_chennai_alerts_hist", "traffic/chennai_alerts_history.json", "https://api.reclaim.city/traffic/v1/chennai/alerts/history?limit=1000"),
    ("traffic_chennai_speeds", "traffic/chennai_speeds.json", "https://api.reclaim.city/traffic/v1/chennai/speeds?limit=500"),
    ("traffic_chennai_speeds_city", "traffic/chennai_speeds_city.json", "https://api.reclaim.city/traffic/v1/chennai/speeds/city"),
    ("traffic_chennai_hotspots", "traffic/chennai_hotspots.json", "https://api.reclaim.city/traffic/v1/chennai/hotspots"),
    ("mtc_db_history_js", "mtc/db_history.js", "https://mtc.reclaimchennai.city/db/history.js"),
    ("mtc_db_sources_js", "mtc/db_sources.js", "https://mtc.reclaimchennai.city/assets/busmap/dbsearch/sources.js"),
    ("cmrl_phpdt_main_js", "cmrl/phpdt_main.js", "https://commuters-data.chennaimetrorail.org/main-es2015.bdca11e4f325c6f40b4b.js"),
    ("cmrl_ridership_pdf", "cmrl/Media-wise-Ridership-details_April_2023-to-November_2026.pdf", "https://chennaimetrorail.org/wp-content/uploads/2026/12/Media-wise-Ridership-details_April_2023-to-November_2026.pdf"),
]


def _download(item: tuple[str, str, str]) -> dict:
    name, rel, url = item
    out = RAW_DIR / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.ok:
            out.write_bytes(r.content)
            print(f"[OK {r.status_code}] {name}: {len(r.content):,} bytes", flush=True)
            return {"name": name, "status": r.status_code, "bytes": len(r.content), "path": str(out), "url": url}
        print(f"[ERR {r.status_code}] {name}", flush=True)
        return {"name": name, "status": r.status_code, "bytes": 0, "error": r.text[:200], "url": url}
    except Exception as exc:
        print(f"[EXC] {name}: {exc}", flush=True)
        return {"name": name, "status": None, "bytes": 0, "error": str(exc), "url": url}


def main() -> None:
    with ThreadPoolExecutor(max_workers=6) as pool:
        res = list(pool.map(_download, TARGETS))

    # Inspect CMRL JS & MTC history JS for underlying data URLs
    extra_hints = {}
    cmrl_js = RAW_DIR / "cmrl" / "phpdt_main.js"
    if cmrl_js.exists():
        txt = cmrl_js.read_text(encoding="utf-8", errors="ignore")
        extra_hints["cmrl_urls"] = sorted(set(re.findall(r"https?://[a-zA-Z0-9._:/-]+", txt)))[:30]
        extra_hints["cmrl_paths"] = sorted(set(re.findall(r"""["']([a-zA-Z0-9_/-]*(?:phpdt|station|ridership|passenger|api)[^"']*)["']""", txt, re.I)))[:40]

    mtc_hist = RAW_DIR / "mtc" / "db_history.js"
    if mtc_hist.exists():
        txt = mtc_hist.read_text(encoding="utf-8", errors="ignore")
        extra_hints["mtc_history_urls"] = sorted(set(re.findall(r"""["']([^"']*\.(?:json|csv|tsv|txt|bin)[^"']*|https?://[^"']+)["']""", txt)))[:50]

    mtc_src = RAW_DIR / "mtc" / "db_sources.js"
    if mtc_src.exists():
        extra_hints["mtc_db_sources_snippet"] = mtc_src.read_text(encoding="utf-8", errors="ignore")[:2500]

    sr_html = RAW_DIR / "suburban" / "sr_1218.html"
    if sr_html.exists():
        txt = sr_html.read_text(encoding="utf-8", errors="ignore")
        clean = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", txt, flags=re.S | re.I)).split())
        idx = clean.lower().find("tambaram")
        extra_hints["sr_1218_excerpt"] = clean[max(0, idx - 200): idx + 2500] if idx != -1 else clean[:2000]

    summary = {"downloads": res, "hints": extra_hints}
    (RAW_DIR / "download_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Saved download_summary.json", flush=True)


if __name__ == "__main__":
    main()
