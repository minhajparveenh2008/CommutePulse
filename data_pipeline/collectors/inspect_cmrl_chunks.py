import json
from pathlib import Path
import re
import requests

raw = Path("commutepulse/data/raw")
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}

out = {}
for cid in ["12", "13"]:
    txt = (raw / "cmrl" / f"chunk_{cid}.js").read_text(encoding="utf-8", errors="ignore")
    out[f"chunk_{cid}_methods"] = sorted(set(re.findall(r"(?:get|post|fetch)[A-Za-z0-9_]+\(", txt)))[:30]
    out[f"chunk_{cid}_strings"] = sorted(set(
        s for s in re.findall(r'["\']([A-Za-z0-9_./:?=&-]{4,80})["\']', txt)
        if any(k in s.lower() for k in ("phpdt", "flow", "ridership", "station", "corridor", "api", "http", "passenger", "peak"))
    ))[:40]

# Also search phpdt_main.js for commuters-dataapi paths
main_txt = (raw / "cmrl" / "phpdt_main.js").read_text(encoding="utf-8", errors="ignore")
idx = main_txt.find("commuters-dataapi")
if idx != -1:
    out["phpdt_main_around_api"] = main_txt[max(0, idx - 200): idx + 400]

# Inspect MTC db_data crowding & bunching
d = json.loads((raw / "mtc" / "db_data.json").read_text(encoding="utf-8"))
out["mtc_crowding"] = d.get("crowding")
out["mtc_bunching_keys"] = list(d.get("bunching", {}).keys()) if isinstance(d.get("bunching"), dict) else type(d.get("bunching")).__name__
out["mtc_bunching_sample"] = str(d.get("bunching"))[:800]
out["mtc_fleet_by_hour"] = d.get("fleet_by_hour")

# Inspect live_now & rt_trip_updates fields
tu = json.loads((raw / "mtc" / "rt_trip_updates.json").read_text(encoding="utf-8"))
out["rt_trip_updates_count"] = len(tu.get("entity", []))
out["rt_trip_update_sample"] = tu.get("entity", [])[:1]

(raw / "cmrl_chunk_and_mtc_details.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print("Wrote cmrl_chunk_and_mtc_details.json", flush=True)
