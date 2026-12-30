import json
from pathlib import Path
import re
import zipfile
import requests

raw = Path("commutepulse/data/raw")
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}


def main():
    out = {}
    zips = {}
    for zname in [
        "mtc/mtc_gtfs.zip",
        "cmrl/chennai_metro_gtfs.zip",
        "suburban/chennai_suburban_gtfs.zip",
    ]:
        zp = raw / zname
        with zipfile.ZipFile(zp) as zf:
            zips[zname] = {n: zf.getinfo(n).file_size for n in zf.namelist()}
    out["gtfs_zips"] = zips

    db_html = (raw / "mtc" / "mtc_db.html").read_text(encoding="utf-8", errors="ignore")
    hist_js = (raw / "mtc" / "db_history.js").read_text(encoding="utf-8", errors="ignore")
    out["mtc_db_fetches"] = re.findall(r"fetch\([\"'`]([^\"'`]+)", db_html)[:30]
    out["mtc_hist_fetches"] = re.findall(r"fetch\([\"'`]([^\"'`]+)", hist_js)[:30]
    # Also grab any relative .json references in db_html
    out["mtc_db_json_refs"] = sorted(set(re.findall(r"[a-zA-Z0-9_/-]+\.json", db_html + "\n" + hist_js)))[:30]

    # Inspect CMRL PHPDT JS bundle
    phpdt_js = (raw / "cmrl" / "phpdt_main.js").read_text(encoding="utf-8", errors="ignore")
    cmrl_urls = sorted(set(re.findall(r"https?://[^\s\"'<>]*(?:chennaimetrorail|cmrl)[^\s\"'<>]*", phpdt_js)))
    phpdt_matches = []
    for m in re.finditer(r"phpdt", phpdt_js, re.I):
        s = max(0, m.start() - 80)
        e = min(len(phpdt_js), m.end() + 140)
        phpdt_matches.append(phpdt_js[s:e])
        if len(phpdt_matches) >= 10:
            break
    out["cmrl_domains"] = cmrl_urls[:20]
    out["cmrl_phpdt_snippets"] = phpdt_matches

    # Fetch MTC DB actual data files if discovered
    mtc_db_downloads = {}
    for rel in ["data.json", "route/index.json", "bus/index.json"]:
        url = f"https://mtc.reclaimchennai.city/db/{rel}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=12)
            mtc_db_downloads[rel] = {"status": r.status_code, "bytes": len(r.content)}
            if r.ok:
                save_p = raw / "mtc" / f"db_{rel.replace('/', '_')}"
                save_p.write_bytes(r.content)
        except Exception as exc:
            mtc_db_downloads[rel] = {"error": str(exc)}
    out["mtc_db_downloads"] = mtc_db_downloads

    # Inspect Chennai traffic alerts & speeds samples
    alerts_p = raw / "traffic" / "chennai_alerts.json"
    if alerts_p.exists():
        al = json.loads(alerts_p.read_text(encoding="utf-8"))
        out["traffic_alerts_sample"] = al.get("features", [])[:3]

    speeds_p = raw / "traffic" / "chennai_speeds.json"
    if speeds_p.exists():
        sp = json.loads(speeds_p.read_text(encoding="utf-8"))
        out["traffic_speeds_count"] = len(sp.get("features", []))
        out["traffic_speeds_sample"] = sp.get("features", [])[:2]

    (raw / "bundle_inspection.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("Wrote bundle_inspection.json", flush=True)


if __name__ == "__main__":
    main()
