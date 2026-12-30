from __future__ import annotations
import json
from pathlib import Path
import re
import requests

BASE_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = BASE_DIR / "data" / "raw"
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}


def main() -> None:
    report = {}

    # 1. Inspect feeds.json for Chennai feeds (MTC, CMRL, SRR/MRTS)
    feeds_path = RAW_DIR / "mtc" / "feeds.json"
    if feeds_path.exists():
        feeds_data = json.loads(feeds_path.read_text(encoding="utf-8"))
        chennai_feeds = []
        for f in feeds_data.get("feeds", []):
            txt = json.dumps(f).lower()
            if any(k in txt for k in ("chennai", "mtc", "cmrl", "suburban", "mrts", "srr")):
                chennai_feeds.append(f)
        report["chennai_feeds_in_catalog"] = chennai_feeds
        (RAW_DIR / "mtc" / "chennai_feeds_filtered.json").write_text(
            json.dumps(chennai_feeds, indent=2), encoding="utf-8"
        )

    # 2. Sample live RT & vehicle payloads
    for name, rel in [
        ("rt_status", "mtc/rt_status.json"),
        ("rt_vehicle_sample", "mtc/rt_vehicle_positions.json"),
        ("rt_trip_sample", "mtc/rt_trip_updates.json"),
        ("live_now_sample", "mtc/live_now.json"),
        ("transit_systems", "mtc/transit_systems.json"),
    ]:
        p = RAW_DIR / rel
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if name == "rt_status":
                report[name] = d
            elif name in ("rt_vehicle_sample", "rt_trip_sample"):
                report[name] = {"header": d.get("header"), "count": len(d.get("entity", [])), "first_2": d.get("entity", [])[:2]}
            elif name == "live_now_sample":
                report[name] = {"about": d.get("about"), "fields": d.get("fields"), "count": len(d.get("v", [])), "first_3": d.get("v", [])[:3]}
            elif name == "transit_systems":
                sys_list = [s for s in d.get("systems", []) if any(k in json.dumps(s).lower() for k in ("mtc", "cmrl", "chennai", "suburban", "mrts"))]
                report["chennai_transit_systems"] = sys_list

    # 3. Fetch OpenAPI specs, traffic, police, MTC DB scripts, CMRL JS bundle, and CMRL ridership PDF
    extra_urls = [
        ("transit_openapi", "mtc/transit_openapi.json", "https://api.reclaim.city/transit/v1/openapi.json"),
        ("traffic_openapi", "traffic/traffic_openapi.json", "https://api.reclaim.city/traffic/v1/openapi.json"),
        ("police_public", "traffic/police_reports_public.json", "https://police.reclaimchennai.city/api/reports/public"),
        ("mtc_db_sources_js", "mtc/db_sources.js", "https://mtc.reclaimchennai.city/assets/busmap/dbsearch/sources.js"),
        ("mtc_db_history_js", "mtc/db_history.js", "https://mtc.reclaimchennai.city/db/history.js"),
        ("cmrl_main_js", "cmrl/phpdt_main.js", "https://commuters-data.chennaimetrorail.org/main-es2015.bdca11e4f325c6f40b4b.js"),
        ("cmrl_ridership_pdf", "cmrl/Media-wise-Ridership-details_April_2023-to-November_2026.pdf", "https://chennaimetrorail.org/wp-content/uploads/2026/12/Media-wise-Ridership-details_April_2023-to-November_2026.pdf"),
    ]
    extra_status = {}
    for key, rel, url in extra_urls:
        out = RAW_DIR / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            extra_status[key] = {"status": r.status_code, "bytes": len(r.content), "url": url}
            if r.ok:
                out.write_bytes(r.content)
        except Exception as exc:
            extra_status[key] = {"error": str(exc), "url": url}
    report["extra_fetches"] = extra_status

    # 4. Extract API URLs from CMRL PHPDT JS bundle and MTC DB JS
    cmrl_js = RAW_DIR / "cmrl" / "phpdt_main.js"
    if cmrl_js.exists():
        txt = cmrl_js.read_text(encoding="utf-8", errors="ignore")
        urls = sorted(set(re.findall(r"https?://[a-zA-Z0-9._:/-]+", txt)))
        endpoints = sorted(set(re.findall(r"""["'](/api/[^"']+|https?://[^"']*phpdt[^"']*|[^"']*station[^"']*)["']""", txt, re.I)))
        report["cmrl_phpdt_js_hints"] = {"urls": urls[:25], "endpoints": endpoints[:30]}

    mtc_hist = RAW_DIR / "mtc" / "db_history.js"
    if mtc_hist.exists():
        txt = mtc_hist.read_text(encoding="utf-8", errors="ignore")
        urls = sorted(set(re.findall(r"""https?://[^\s"'`<>]+|["'][^"']*\.(?:json|csv|parquet)[^"']*["']""", txt)))
        report["mtc_db_history_hints"] = urls[:40]

    mtc_src = RAW_DIR / "mtc" / "db_sources.js"
    if mtc_src.exists():
        txt = mtc_src.read_text(encoding="utf-8", errors="ignore")
        report["mtc_db_sources_snippet"] = txt[:2500]

    # 5. Extract readable text from sr_1218.html
    sr_html = RAW_DIR / "suburban" / "sr_1218.html"
    if sr_html.exists():
        txt = sr_html.read_text(encoding="utf-8", errors="ignore")
        clean = re.sub(r"<script.*?</script>|<style.*?</style>", " ", txt, flags=re.S | re.I)
        clean = re.sub(r"<[^>]+>", " ", clean)
        clean = " ".join(clean.split())
        idx = clean.lower().find("tambaram")
        report["sr_1218_excerpt"] = clean[max(0, idx - 200): idx + 2200] if idx != -1 else clean[:2000]

    out_summary = RAW_DIR / "deep_audit_summary.json"
    out_summary.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Deep audit complete ->", out_summary, flush=True)


if __name__ == "__main__":
    main()
